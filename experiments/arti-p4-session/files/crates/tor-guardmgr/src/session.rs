//! Offline selection uses the same sampling and monitor path as circuit construction.
use super::*;
use std::io;
use tor_persist::{
    DurableStateMgr,
    session::{self, Capture, Coordinator, Key, Operation},
};

/// A single real selection, monitor, and separate usability decision.
pub struct Selection {
    op: Operation,
    monitor: GuardMonitor,
    #[cfg(feature = "session-observe")]
    before_success: Option<(
        futures::channel::oneshot::Sender<()>,
        futures::channel::oneshot::Receiver<()>,
    )>,
    usable: GuardUsable,
}
impl Selection {
    /// Hold a completed attempt immediately before its monitor publishes success.
    #[cfg(feature = "session-observe")]
    pub fn hold_publication(
        &mut self,
    ) -> (
        futures::channel::oneshot::Receiver<()>,
        futures::channel::oneshot::Sender<()>,
    ) {
        let (notify, entered) = futures::channel::oneshot::channel();
        let (resume, wait) = futures::channel::oneshot::channel();
        self.before_success = Some((notify, wait));
        (entered, resume)
    }
    /// Cancel from another task without touching GuardMgr.
    pub fn handle(&self) -> session::Cancel {
        self.op.handle()
    }
    /// Consume the monitor exactly once while the operation is still live.
    pub async fn connect(
        mut self,
        attempt: impl std::future::Future<Output = io::Result<()>>,
    ) -> io::Result<Usability> {
        self.op.admit().await?;
        match self.op.run(attempt).await? {
            Ok(()) => {
                #[cfg(feature = "session-observe")]
                if let Some((entered, resume)) = self.before_success.take() {
                    let _ = entered.send(());
                    let _ = resume.await;
                }
                self.monitor.succeeded();
            }
            Err(e) => {
                self.monitor.failed();
                return Err(e);
            }
        }
        Ok(Usability {
            op: self.op,
            usable: self.usable,
        })
    }
    /// Run a local attempt and await the upstream usability decision.
    pub async fn attempt(
        self,
        attempt: impl std::future::Future<Output = io::Result<()>>,
    ) -> io::Result<Operation> {
        self.connect(attempt).await?.finish().await
    }
}
/// The monitor has already reported success. Only application usability remains.
pub struct Usability {
    op: Operation,
    usable: GuardUsable,
}
impl Usability {
    /// Hold a real GuardUsable receiver for a deterministic host race.
    #[cfg(feature = "session-observe")]
    pub fn hold(&mut self) -> impl FnOnce() + use<> {
        let (decision, sender) = GuardUsable::new_uncertain();
        self.usable = decision;
        move || {
            let _ = sender.send(true);
        }
    }

    /// Resolve upstream usability with a final lifecycle check.
    pub async fn finish(mut self) -> io::Result<Operation> {
        if !self.op.run(self.usable).await?.map_err(io::Error::other)? {
            return Err(io::Error::other("Guard unusable"));
        }
        Ok(self.op)
    }
}
impl<R: Runtime> GuardMgr<R> {
    /// Stop the real FIFO consumer between reports. Its Guard lock stays free.
    #[cfg(feature = "session-observe")]
    pub async fn hold_reports(&self) -> impl FnOnce() + use<R> {
        let (notify, entered) = futures::channel::oneshot::channel();
        let (resume, wait) = futures::channel::oneshot::channel();
        self.inner
            .lock()
            .unwrap()
            .ctrl
            .unbounded_send(daemon::Msg::Pause(notify, wait))
            .unwrap();
        entered.await.unwrap();
        move || {
            let _ = resume.send(());
        }
    }
    /// Host witness for the FIFO cutoff and actual applied monitor results.
    #[cfg(feature = "session-observe")]
    pub fn report_progress(&self) -> (bool, usize, usize) {
        let inner = self.inner.lock().unwrap();
        (inner.final_queued, inner.abandoned_reports, inner.successes)
    }
    /// Count outcomes after processing all earlier monitor messages in the host lab.
    #[cfg(feature = "session-observe")]
    pub async fn monitor_counts(&self) -> (usize, usize) {
        self.flush_msg_queue().await;
        let inner = self.inner.lock().unwrap();
        (inner.abandoned_reports, inner.successes)
    }
    /// Empty fallbacks and no bridges for the offline profile.
    pub fn new_offline(runtime: R, owner: DurableStateMgr) -> Result<Self, GuardMgrError> {
        let manager = Self::new(runtime, owner, &config::testing::TestConfig::default())?;
        manager
            .inner
            .lock()
            .unwrap()
            .update(manager.runtime.wallclock(), manager.runtime.now());
        Ok(manager)
    }
    /// Capture the current Guard sets under the component lock.
    pub fn session_capture(&self, co: &Coordinator) -> io::Result<Capture> {
        let mut inner = self.inner.lock().unwrap();
        inner.update(self.runtime.wallclock(), self.runtime.now());
        co.capture(Key::Guards, &inner.guards)
    }
    /// Enqueue the retirement cutoff in the monitor FIFO and await its snapshot.
    pub async fn session_final(&self) -> io::Result<Vec<u8>> {
        let (reply, done) = futures::channel::oneshot::channel();
        {
            let inner = self.inner.lock().unwrap();
            inner
                .ctrl
                .unbounded_send(daemon::Msg::FinalSnapshot(reply))
                .map_err(|_| io::Error::other("Guard status daemon stopped"))?;
            #[cfg(feature = "session-observe")]
            {
                let mut inner = inner;
                inner.final_queued = true;
            }
        }
        done.await.map_err(io::Error::other)?
    }
    /// Advance the explicitly synthetic fixture field for changed-write measurements.
    pub fn advance_lab_revision(&self, status: &session::Status) -> io::Result<u64> {
        let mut inner = self.inner.lock().unwrap();
        status.running()?;
        let v = inner
            .guards
            .remaining
            .entry("lab_revision".into())
            .or_insert(0.into());
        let next = v
            .as_u64()
            .and_then(|n| n.checked_add(1))
            .ok_or_else(|| io::Error::other("invalid lab revision"))?;
        *v = next.into();
        Ok(next)
    }
    /// Select and capture atomically, then submit outside the Guard lock.
    pub fn session_select(&self, co: &Coordinator, usage: GuardUsage) -> io::Result<Selection> {
        let _slot = co.reserve_selection()?;
        let (capture, sample, id, monitor, usable) = {
            let mut inner = self.inner.lock().unwrap();
            let (hop, monitor, usable) = self
                .select_guard_locked(usage, &mut inner)
                .map_err(io::Error::other)?;
            if tor_linkspec::HasAddrs::addrs(&hop).next().is_none() {
                return Err(io::Error::other("no Guard address"));
            }
            let sample = match hop.sample.as_ref() {
                Some(GuardSetSelector::Default) => "default",
                Some(GuardSetSelector::Restricted) => "restricted",
                #[cfg(feature = "bridge-client")]
                Some(GuardSetSelector::Bridges) => "bridges",
                None => return Err(io::Error::other("fallback outside guard sample")),
            };
            let id = serde_json::to_value(GuardId::from_relay_ids(&hop))?;
            (
                co.capture(Key::Guards, &inner.guards)?,
                sample,
                id,
                monitor,
                usable,
            )
        };
        Ok(Selection {
            op: co.operation(capture, sample, id)?,
            monitor,
            #[cfg(feature = "session-observe")]
            before_success: None,
            usable,
        })
    }
}
