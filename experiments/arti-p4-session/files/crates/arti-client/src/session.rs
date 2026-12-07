//! Offline client-owned Guard and timeout state.
use crate::err::ErrorDetail;
use futures::{
    FutureExt, StreamExt,
    channel::{mpsc, oneshot},
    task::SpawnExt,
};
use std::{
    io,
    sync::{Arc, Mutex},
    time::Duration,
};
use tor_circmgr::timeouts::SessionEstimator;
use tor_guardmgr::{GuardMgr, GuardUsage, Selection};
use tor_persist::{
    DurableStateMgr,
    session::{Completion, Coordinator, Key, Status},
};
use tor_rtcompat::Runtime;

async fn finish(result: io::Result<Completion>) -> io::Result<()> {
    result?.await.map_err(io::Error::other)?
}

struct Components<R: Runtime> {
    guards: GuardMgr<R>,
    timeouts: SessionEstimator,
}
#[cfg(feature = "session-observe")]
type Pause = Arc<Mutex<Option<(oneshot::Sender<()>, oneshot::Receiver<()>)>>>;
struct Command {
    key: Key,
    reply: oneshot::Sender<io::Result<()>>,
}
/// One client lifetime. All admission and maintenance use the same physical writer.
pub struct Session<R: Runtime> {
    parts: Arc<Components<R>>,
    co: Arc<Coordinator>,
    commands: Mutex<Option<mpsc::Sender<Command>>>,
    #[cfg(feature = "session-observe")]
    due: Mutex<Option<oneshot::Sender<()>>>,
    #[cfg(feature = "session-observe")]
    dispatch_pause: Pause,
}
impl<R: Runtime> Session<R> {
    pub(crate) fn start(rt: R, owner: DurableStateMgr) -> Result<Self, ErrorDetail> {
        let timeouts = SessionEstimator::load(&owner).map_err(ErrorDetail::StateMgrSetup)?;
        let guards =
            GuardMgr::new_offline(rt.clone(), owner.clone()).map_err(ErrorDetail::GuardMgrSetup)?;
        let parts = Arc::new(Components { guards, timeouts });
        let final_parts = parts.clone();
        let co = Arc::new(
            Coordinator::start(owner, move |key| match key {
                // This closure runs on the physical writer. The independent async
                // status daemon needs neither the writer nor a storage permit to reply.
                Key::Guards => futures::executor::block_on(final_parts.guards.session_final()),
                Key::Timeouts => final_parts.timeouts.final_bytes(),
            })
            .map_err(|e| ErrorDetail::StateMgrSetup(tor_persist::gate::storage_error(e)))?,
        );
        let (send, mut recv) = mpsc::channel::<Command>(1);
        let worker = Arc::downgrade(&co);
        let components = Arc::downgrade(&parts);
        let clock = rt.clone();
        #[cfg(feature = "session-observe")]
        let (due, injected_tick) = oneshot::channel::<()>();
        #[cfg(feature = "session-observe")]
        let dispatch_pause = Pause::default();
        #[cfg(feature = "session-observe")]
        let pause = dispatch_pause.clone();
        rt.spawn(async move {
            let delay = clock.sleep(Duration::from_secs(60));
            #[cfg(feature = "session-observe")]
            let delay = futures::future::select(Box::pin(delay), injected_tick).map(|_| ());
            let mut tick = delay.boxed().fuse();
            loop {
                let cmd = futures::select_biased! {
                    _ = tick => None,
                    request = recv.next().fuse() => match request {
                        Some(command) => Some(command),
                        None => break,
                    },
                };
                let (Some(co), Some(parts)) = (worker.upgrade(), components.upgrade()) else {
                    break;
                };
                let flush = |key| {
                    let capture = match key {
                        Key::Guards => parts.guards.session_capture(&co),
                        Key::Timeouts => parts.timeouts.capture(&co),
                    }?;
                    co.flush(capture)
                };
                if let Some(cmd) = cmd {
                    #[cfg(feature = "session-observe")]
                    {
                        let pending = pause.lock().unwrap().take();
                        if let Some((entered, resume)) = pending {
                            let _ = entered.send(());
                            let _ = resume.await;
                        }
                    }
                    let _ = cmd.reply.send(finish(flush(cmd.key)).await);
                } else {
                    for key in [Key::Guards, Key::Timeouts] {
                        if let Err(e) = finish(flush(key)).await {
                            tracing::warn!("Periodic state capture: {e}");
                        }
                    }
                    tick = clock.sleep(Duration::from_secs(60)).boxed().fuse();
                }
            }
        })
        .map_err(|e| {
            ErrorDetail::StateMgrSetup(tor_persist::gate::storage_error(io::Error::other(e)))
        })?;
        Ok(Self {
            parts,
            co,
            commands: Mutex::new(Some(send)),
            #[cfg(feature = "session-observe")]
            due: Mutex::new(Some(due)),
            #[cfg(feature = "session-observe")]
            dispatch_pause,
        })
    }
    pub(crate) fn estimator(&self) -> &SessionEstimator {
        &self.parts.timeouts
    }
    pub(crate) fn guards(&self) -> &GuardMgr<R> {
        &self.parts.guards
    }
    /// Inspect processed monitor outcomes in the host lab.
    #[cfg(feature = "session-observe")]
    pub async fn monitor_counts(&self) -> (usize, usize) {
        self.parts.guards.monitor_counts().await
    }
    /// Make the first timer ready while an ordinary write is held.
    #[cfg(feature = "session-observe")]
    pub fn expire_test_tick(&self) {
        self.due.lock().unwrap().take().unwrap().send(()).unwrap();
    }
    /// Pause the next trigger at dispatch, before component capture.
    #[cfg(feature = "session-observe")]
    pub fn hold_next_trigger(&self) -> (oneshot::Receiver<()>, oneshot::Sender<()>) {
        let (notify, entered) = oneshot::channel();
        let (resume, wait) = oneshot::channel();
        *self.dispatch_pause.lock().unwrap() = Some((notify, wait));
        (entered, resume)
    }
    /// Pause only the Guard status consumer.
    #[cfg(feature = "session-observe")]
    pub async fn hold_reports(&self) -> impl FnOnce() + use<R> {
        self.parts.guards.hold_reports().await
    }
    /// Observe the final-fence publication and processed monitor counts.
    #[cfg(feature = "session-observe")]
    pub fn report_progress(&self) -> (bool, usize, usize) {
        self.parts.guards.report_progress()
    }
    /// Start a real Guard selection and its independent operation lifetime.
    pub fn select(&self, usage: GuardUsage) -> io::Result<Selection> {
        self.parts.guards.session_select(&self.co, usage)
    }
    /// Queue a capture on the periodic maintenance task. Full returns WouldBlock.
    pub fn maintain(&self, key: Key) -> io::Result<Completion> {
        let (reply, rx) = oneshot::channel();
        self.commands
            .lock()
            .unwrap()
            .as_mut()
            .ok_or(io::ErrorKind::Interrupted)?
            .try_send(Command { key, reply })
            .map_err(|e| {
                if e.is_full() {
                    io::ErrorKind::WouldBlock
                } else {
                    io::ErrorKind::Interrupted
                }
            })?;
        Ok(rx)
    }
    /// Synthetic source mutation used only by the changed-write experiment.
    pub fn advance_lab_revision(&self) -> io::Result<u64> {
        self.parts.guards.advance_lab_revision(&self.co.status())
    }
    /// Record a third-hop timing observation in the owned estimator.
    pub fn note_completed(&self, delay: Duration) -> io::Result<()> {
        self.parts.timeouts.note_completed(delay, &self.co.status())
    }
    /// Observe without retaining the namespace.
    pub fn status(&self) -> Status {
        self.co.status()
    }
    /// Retire now. The sole waiter resolves after final persistence and writer join.
    pub fn close(&self) -> Option<Completion> {
        let wait = self.co.close();
        self.commands.lock().unwrap().take();
        wait
    }
}
impl<R: Runtime> Drop for Session<R> {
    fn drop(&mut self) {
        self.close();
    }
}
