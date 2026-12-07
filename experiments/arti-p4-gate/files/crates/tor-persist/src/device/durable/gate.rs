//! Ordered Guard checkpoints for a single acquired durable storage session.
use super::*;
use futures::{channel::oneshot, task::AtomicWaker};
use std::sync::{
    atomic::{AtomicU8, AtomicUsize},
    mpsc,
};
use std::task::Poll;

const PENDING: u8 = 0;
const READY: u8 = 1;
const ACTIVE: u8 = 2;
const CANCELLED: u8 = 3;
const FAILED: u8 = 4;
const FINISHED: u8 = 5;

/// Counted sink for this offline port. The transition to ACTIVE admits exactly one attempt.
#[derive(Default)]
pub struct AttemptSink(AtomicUsize);
impl AttemptSink {
    /// Return the number of admitted attempts.
    pub fn count(&self) -> usize {
        self.0.load(Ordering::Acquire)
    }
}

/// Each request belongs to exactly one capture on one owner and mount.
pub struct Request {
    generation: u32,
    identity: Option<serde_json::Value>,
    phase: AtomicU8,
    waiter: AtomicWaker,
    active: AtomicWaker,
}
impl Request {
    /// Return the sequence number within this gate lifetime.
    pub fn generation(&self) -> u32 {
        self.generation
    }
    fn mark_invalid(&self, phase: u8) {
        let _ = self
            .phase
            .try_update(Ordering::AcqRel, Ordering::Acquire, |s| {
                (!matches!(s, CANCELLED | FAILED)).then_some(phase)
            });
    }
    fn notify(&self) {
        self.waiter.wake();
        self.active.wake();
    }
    /// Revoke this request and wake its activation and active-operation waiters.
    pub fn cancel(&self) {
        self.mark_invalid(CANCELLED);
        self.notify();
    }
    /// Whether this request was cancelled or superseded.
    pub fn cancelled(&self) -> bool {
        self.phase.load(Ordering::Acquire) == CANCELLED
    }
    /// Single activation waiter. Registration precedes the state check.
    pub async fn wait(&self) -> io::Result<()> {
        std::future::poll_fn(|cx| {
            self.waiter.register(cx.waker());
            match self.phase.load(Ordering::Acquire) {
                PENDING => Poll::Pending,
                READY | ACTIVE | FINISHED => Poll::Ready(Ok(())),
                CANCELLED => Poll::Ready(Err(io::ErrorKind::Interrupted.into())),
                _ => Poll::Ready(Err(unhealthy())),
            }
        })
        .await
    }
    /// An admitted operation can await revocation while it owns a future channel.
    pub async fn revoked(&self) {
        std::future::poll_fn(|cx| {
            self.active.register(cx.waker());
            if matches!(self.phase.load(Ordering::Acquire), CANCELLED | FAILED) {
                Poll::Ready(())
            } else {
                Poll::Pending
            }
        })
        .await
    }
    /// Consume the ready receipt for this identity at the counted attempt boundary.
    pub fn admit(&self, identity: &serde_json::Value, sink: &AttemptSink) -> bool {
        if self.identity.as_ref() != Some(identity) {
            return false;
        }
        if self
            .phase
            .compare_exchange(READY, ACTIVE, Ordering::AcqRel, Ordering::Acquire)
            .is_err()
        {
            return false;
        }
        sink.0.fetch_add(1, Ordering::AcqRel);
        true
    }
}

#[derive(Default)]
struct Current {
    issued: u32,
    generation: u32,
    request: Option<Arc<Request>>,
}
#[derive(Default)]
pub(super) struct Control {
    current: Mutex<Current>,
    retired: Arc<AtomicBool>,
    failed: Arc<AtomicBool>,
    jobs: AtomicUsize,
    peak: AtomicUsize,
    payload: AtomicUsize,
    payload_peak: AtomicUsize,
}
impl Control {
    pub(super) fn retire(&self, failed: bool) {
        let mut c = self.current.lock().unwrap();
        self.retired.store(true, Ordering::Release);
        let old = c.request.take();
        if let Some(r) = &old {
            r.mark_invalid(if failed { FAILED } else { CANCELLED });
        }
        drop(c);
        if let Some(r) = old {
            r.notify();
        }
    }
}

/// A memory-only observer with no namespace, writer or worker handle.
#[derive(Clone)]
pub struct Status {
    retired: Arc<AtomicBool>,
    failed: Arc<AtomicBool>,
}
impl Status {
    /// Observe storage and owner eligibility using two atomic reads.
    pub fn eligible(&self) -> bool {
        !self.retired.load(Ordering::Acquire) && !self.failed.load(Ordering::Acquire)
    }
    /// Observe the failure latch for the original mount.
    pub fn uncertain(&self) -> bool {
        self.failed.load(Ordering::Acquire)
    }
}

/// Actual worker completion, independently observable after prompt cancellation.
pub type Completion = oneshot::Receiver<io::Result<()>>;
struct Job {
    request: Arc<Request>,
    bytes: Vec<u8>,
    done: oneshot::Sender<io::Result<()>>,
}
/// Capture order within a single mount and owner. Cannot be forged or cloned.
pub struct Revision {
    domain: Weak<Control>,
    number: u32,
}

/// One writer thread, one queue slot. Drop after the activation waiter has returned.
pub struct GuardGate {
    control: Arc<Control>,
    sender: Option<mpsc::SyncSender<Job>>,
    producer: Mutex<()>,
    thread: Option<std::thread::JoinHandle<()>>,
}
impl GuardGate {
    /// Bind one worker to an already acquired owner.
    pub fn start(owner: &DurableStateMgr) -> io::Result<Self> {
        let mut ns = owner.lock()?;
        owner.owner_epoch(&ns).map_err(io::Error::other)?;
        if ns.gate.is_some() {
            return Err(io::ErrorKind::AlreadyExists.into());
        }
        let control = Arc::new(Control {
            failed: owner.failed.clone(),
            ..Default::default()
        });
        let (sender, receiver) = mpsc::sync_channel::<Job>(1);
        let state = owner.clone();
        let lease = control.clone();
        #[cfg(target_os = "espidf")]
        crate::state_blob::configure_worker()?;
        let spawned = std::thread::Builder::new()
            .name("guard-persist".into())
            .stack_size(16384)
            .spawn(move || {
                for job in receiver {
                    let result = persist(&state, &lease, &job);
                    let next = if result.is_err() {
                        FAILED
                    } else if job.request.identity.is_some() {
                        READY
                    } else {
                        FINISHED
                    };
                    let _ = job.request.phase.compare_exchange(
                        PENDING,
                        next,
                        Ordering::AcqRel,
                        Ordering::Acquire,
                    );
                    job.request.waiter.wake();
                    let capacity = job.bytes.capacity();
                    drop(job.bytes);
                    lease.payload.fetch_sub(capacity, Ordering::AcqRel);
                    lease.jobs.fetch_sub(1, Ordering::AcqRel);
                    let _ = job.done.send(result);
                }
                let mut ns = state.shared.lock().unwrap();
                ns.gate = None;
            });
        #[cfg(target_os = "espidf")]
        crate::state_blob::restore_worker();
        let thread = spawned?;
        ns.gate = Some(control.clone());
        ns.guard_revision = 0;
        Ok(Self {
            control,
            sender: Some(sender),
            producer: Mutex::new(()),
            thread: Some(thread),
        })
    }

    #[cfg(test)]
    pub(super) fn exhaust_revisions(&self) {
        self.control.current.lock().unwrap().issued = u32::MAX;
    }

    /// Observe this lease without keeping any session or capability alive.
    pub fn status(&self) -> Status {
        Status {
            retired: self.control.retired.clone(),
            failed: self.control.failed.clone(),
        }
    }

    /// Maximum outstanding job count and aggregate serialized buffer capacity.
    pub fn peaks(&self) -> (usize, usize) {
        (
            self.control.peak.load(Ordering::Acquire),
            self.control.payload_peak.load(Ordering::Acquire),
        )
    }

    /// Stamp a capture under the source lock, before taking its snapshot.
    pub fn revision(&self) -> io::Result<Revision> {
        let mut c = self.control.current.lock().unwrap();
        if self.control.retired.load(Ordering::Acquire) {
            return Err(unhealthy());
        }
        c.issued = c
            .issued
            .checked_add(1)
            .ok_or_else(|| io::Error::other("Guard generation exhausted"))?;
        Ok(Revision {
            domain: Arc::downgrade(&self.control),
            number: c.issued,
        })
    }

    /// Call while holding the source GuardMgr lock. No storage lock or I/O here.
    /// A maintenance capture uses None and can never be admitted.
    pub fn submit<S: Serialize>(
        &self,
        revision: Revision,
        sets: &S,
        selected: Option<(&str, serde_json::Value)>,
    ) -> io::Result<(Arc<Request>, Completion)> {
        let _producer = self
            .producer
            .try_lock()
            .map_err(|_| io::ErrorKind::WouldBlock)?;
        if !self.status().eligible() {
            return Err(unhealthy());
        }
        if self.control.jobs.load(Ordering::Acquire) >= 2 {
            return Err(io::ErrorKind::WouldBlock.into());
        }
        let mut candidate = Candidate::default();
        serde_json::to_writer(&mut candidate, sets)?;
        if let Some((sample, id)) = &selected {
            let value: serde_json::Value = serde_json::from_slice(&candidate.bytes)?;
            if !matches!(*sample, "default" | "restricted" | "bridges")
                || id.as_object().is_none_or(|obj| obj.len() != 2)
                || id["ed25519"].as_str().is_none_or(|s| s.len() != 43)
                || id["rsa"].as_str().is_none_or(|s| s.len() != 40)
                || !value[*sample]["guards"]
                    .as_array()
                    .is_some_and(|g| g.iter().any(|g| g.get("id") == Some(id)))
            {
                return Err(invalid());
            }
        }
        let mut c = self.control.current.lock().unwrap();
        if self.control.retired.load(Ordering::Acquire) {
            return Err(unhealthy());
        }
        let generation = revision.number;
        if !revision.domain.ptr_eq(&Arc::downgrade(&self.control)) || generation <= c.generation {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        let request = Arc::new(Request {
            generation,
            identity: selected.map(|(_, id)| id),
            phase: PENDING.into(),
            waiter: AtomicWaker::new(),
            active: AtomicWaker::new(),
        });
        let (done, completion) = oneshot::channel();
        let cap = candidate.bytes.capacity();
        let count = self.control.jobs.fetch_add(1, Ordering::AcqRel) + 1;
        let size = self.control.payload.fetch_add(cap, Ordering::AcqRel) + cap;
        let job = Job {
            request: request.clone(),
            bytes: candidate.bytes,
            done,
        };
        if self.sender.as_ref().unwrap().try_send(job).is_err() {
            self.control.jobs.fetch_sub(1, Ordering::AcqRel);
            self.control.payload.fetch_sub(cap, Ordering::AcqRel);
            return Err(io::ErrorKind::WouldBlock.into());
        }
        self.control.peak.fetch_max(count, Ordering::Relaxed);
        self.control.payload_peak.fetch_max(size, Ordering::Relaxed);
        c.generation = generation;
        let old = c.request.replace(request.clone());
        if let Some(r) = &old {
            r.mark_invalid(CANCELLED);
        }
        drop(c);
        if let Some(r) = old {
            r.notify();
        }
        Ok((request, completion))
    }
}
impl Drop for GuardGate {
    fn drop(&mut self) {
        self.control.retire(false);
        drop(self.sender.take());
        if let Some(t) = self.thread.take() {
            t.join().expect("Guard persistence worker");
        }
    }
}
fn persist(state: &DurableStateMgr, lease: &Arc<Control>, job: &Job) -> io::Result<()> {
    // Synchronize with publication before entering the namespace. Never nest
    // the control lock around storage. Cancellation after this point can race I/O.
    {
        let current = lease.current.lock().unwrap();
        if current.generation != job.request.generation
            || job.request.phase.load(Ordering::Acquire) != PENDING
        {
            return Err(io::ErrorKind::Interrupted.into());
        }
    }
    let mut ns = state.lock()?;
    state.owner_epoch(&ns).map_err(io::Error::other)?;
    if lease.retired.load(Ordering::Acquire)
        || !ns.gate.as_ref().is_some_and(|g| Arc::ptr_eq(g, lease))
        || ns.guard_revision >= job.request.generation
        || job.request.phase.load(Ordering::Acquire) != PENDING
    {
        return Err(io::ErrorKind::Interrupted.into());
    }
    let staged = stage(Some(&ns.committed), Some(("guards", &job.bytes)))?;
    if staged != ns.committed {
        ns.persist(staged)?;
    }
    ns.guard_revision = job.request.generation;
    Ok(())
}

/// Convert a checkpoint refusal to the pinned StateMgr error contract.
pub fn storage_error(e: io::Error) -> Error {
    err(Action::Storing, e)
}
