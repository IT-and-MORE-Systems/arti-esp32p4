//! Bounded offline session. The namespace lock belongs to the physical writer.
use super::*;
use futures::{channel::oneshot, task::AtomicWaker};
use std::sync::{
    atomic::{AtomicU8, AtomicUsize},
    mpsc,
};
use std::task::Poll;

const SLOTS: usize = 8;
const BUFFERS: usize = 4;
const WAITING: u8 = 0;
const READY: u8 = 1;
const ACTIVE: u8 = 2;
const REVOKED: u8 = 3;

/// Keys managed by the client components.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Key {
    Guards,
    Timeouts,
}
impl Key {
    fn name(self) -> &'static str {
        match self {
            Self::Guards => "guards",
            Self::Timeouts => "circuit_timeouts",
        }
    }
}
/// Lifetime of the original owner. Closed follows physical join.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    Running,
    Closing,
    Draining,
    Closed,
}
struct Cell {
    phase: AtomicU8,
    wake: AtomicWaker,
    generation: u32,
    revision: u32,
    sample: &'static str,
    id: serde_json::Value,
}
impl Cell {
    fn revoke(&self) {
        self.phase.store(REVOKED, Ordering::Release);
        self.wake.wake();
    }
}
/// Memory-only cancellation for a particular operation, including after slot reuse.
#[derive(Clone)]
pub struct Cancel(Arc<Cell>);
impl Cancel {
    /// Linearizes at the phase store.
    pub fn cancel(&self) {
        self.0.revoke();
    }
    /// Checked generation within the originating session.
    pub fn generation(&self) -> u32 {
        self.0.generation
    }
    /// An admitted, unrevoked operation.
    pub fn active(&self) -> bool {
        self.0.phase.load(Ordering::Acquire) == ACTIVE
    }
}
/// Unique consumer. Mutable borrows serialize checkpoint, usability and I/O waits.
pub struct Operation(Arc<Cell>);
impl Drop for Operation {
    fn drop(&mut self) {
        self.0.revoke();
    }
}
impl Operation {
    /// Independent cancellation capability.
    pub fn handle(&self) -> Cancel {
        Cancel(self.0.clone())
    }
    /// Wait for verified storage and consume the receipt once.
    pub async fn admit(&mut self) -> io::Result<()> {
        std::future::poll_fn(|cx| {
            self.0.wake.register(cx.waker());
            match self
                .0
                .phase
                .compare_exchange(READY, ACTIVE, Ordering::AcqRel, Ordering::Acquire)
            {
                Ok(_) => Poll::Ready(Ok(())),
                Err(WAITING) => Poll::Pending,
                _ => Poll::Ready(Err(interrupted())),
            }
        })
        .await
    }
    /// Run one step with cancellation priority. The final acquire load is the
    /// linearization point for publishing a successful application result.
    pub async fn run<T>(&mut self, work: impl std::future::Future<Output = T>) -> io::Result<T> {
        let mut work = std::pin::pin!(work);
        std::future::poll_fn(|cx| {
            self.0.wake.register(cx.waker());
            if !self.handle().active() {
                return Poll::Ready(Err(interrupted()));
            }
            match work.as_mut().poll(cx) {
                Poll::Ready(value) if self.handle().active() => Poll::Ready(Ok(value)),
                Poll::Ready(_) => Poll::Ready(Err(interrupted())),
                Poll::Pending => Poll::Pending,
            }
        })
        .await
    }
}
fn interrupted() -> io::Error {
    io::ErrorKind::Interrupted.into()
}
fn full() -> io::Error {
    io::ErrorKind::WouldBlock.into()
}
fn next(n: &mut u32) -> io::Result<u32> {
    *n = n
        .checked_add(1)
        .ok_or_else(|| io::Error::other("generation exhausted"))?;
    Ok(*n)
}

struct Budget {
    count: AtomicUsize,
    bytes: AtomicUsize,
    peak: AtomicUsize,
}
struct Payload {
    bytes: Vec<u8>,
    budget: Arc<Budget>,
}
impl Drop for Payload {
    fn drop(&mut self) {
        self.budget
            .bytes
            .fetch_sub(self.bytes.capacity(), Ordering::Relaxed);
        self.budget.count.fetch_sub(1, Ordering::Release);
    }
}
/// An ordered, bounded capture made under the source lock.
pub struct Capture {
    domain: Weak<Control>,
    revision: u32,
    key: Key,
    data: Arc<Payload>,
}
struct Book {
    phase: Phase,
    issued: u32,
    generation: u32,
    accepted: [u32; 2],
    slots: Vec<Weak<Cell>>,
    latest: Option<(u32, Weak<Payload>)>,
    jobs: usize,
    peak_jobs: usize,
    peak_slots: usize,
}
pub(super) struct Control {
    book: Mutex<Book>,
    failed: AtomicBool,
    budget: Arc<Budget>,
}
impl Control {
    pub(super) fn fail(&self) {
        self.failed.store(true, Ordering::Release);
        self.retire();
    }
    fn retire(&self) {
        let mut b = self.book.lock().unwrap();
        if b.phase == Phase::Running {
            b.phase = Phase::Closing;
        }
        for slot in &b.slots {
            if let Some(op) = slot.upgrade() {
                op.revoke();
            }
        }
    }
}
/// Metadata only. Holds neither namespace nor writer.
#[derive(Clone)]
pub struct Status(Arc<Control>);
impl Status {
    /// Check under a component lock before mutating its state. Final capture
    /// takes that same component lock after retirement.
    pub fn running(&self) -> io::Result<()> {
        if self.phase() == Phase::Running {
            Ok(())
        } else {
            Err(interrupted())
        }
    }
    /// Current shutdown phase.
    pub fn phase(&self) -> Phase {
        self.0.book.lock().unwrap().phase
    }
    /// Late physical failure for this domain.
    pub fn uncertain(&self) -> bool {
        self.0.failed.load(Ordering::Acquire)
    }
    /// High-water marks for operations, outstanding commands and serialized bytes.
    pub fn peaks(&self) -> (usize, usize, usize) {
        let b = self.0.book.lock().unwrap();
        (
            b.peak_slots,
            b.peak_jobs,
            self.0.budget.peak.load(Ordering::Relaxed),
        )
    }
}
/// Verified completion of one accepted maintenance update.
pub type Completion = oneshot::Receiver<io::Result<()>>;
struct Job {
    key: Key,
    rev: u32,
    data: Arc<Payload>,
    done: oneshot::Sender<io::Result<()>>,
}
/// One storage worker per acquired owner and one cleanup thread through join.
pub struct Coordinator {
    selecting: Mutex<()>,
    control: Arc<Control>,
    sender: Mutex<Option<mpsc::SyncSender<Job>>>,
    closed: Mutex<Option<Completion>>,
}
fn encode<S: Serialize>(v: &S) -> io::Result<Vec<u8>> {
    let mut buf = Candidate::default();
    serde_json::to_writer(&mut buf, v)?;
    Ok(buf.bytes)
}
/// Encode final component state using the same object limit as maintenance.
pub fn final_bytes<S: Serialize>(value: &S) -> io::Result<Vec<u8>> {
    encode(value)
}
impl Coordinator {
    /// Start after the owner has acquired storage and loaded both components.
    pub fn start(
        owner: DurableStateMgr,
        final_state: impl Fn(Key) -> io::Result<Vec<u8>> + Send + 'static,
    ) -> io::Result<Self> {
        let mut ns = owner.lock()?;
        owner.owner_epoch(&ns).map_err(io::Error::other)?;
        if ns.session.is_some() || ns.gate.is_some() {
            return Err(io::ErrorKind::AlreadyExists.into());
        }
        let control = Arc::new(Control {
            book: Mutex::new(Book {
                phase: Phase::Running,
                issued: 0,
                generation: 0,
                accepted: [0; 2],
                slots: Vec::with_capacity(SLOTS),
                latest: None,
                jobs: 0,
                peak_jobs: 0,
                peak_slots: 0,
            }),
            failed: false.into(),
            budget: Arc::new(Budget {
                bytes: 0.into(),
                count: 0.into(),
                peak: 0.into(),
            }),
        });
        let (sender, rx) = mpsc::sync_channel::<Job>(2);
        let (closed, wait) = oneshot::channel();
        let state = owner.clone();
        let writer = control.clone();
        let cleanup = owner.clone();
        let supervisor = control.clone();
        let (started, ready) = mpsc::sync_channel(0);
        std::thread::Builder::new()
            .name("state-join".into())
            .stack_size(8192)
            .spawn(move || {
                #[cfg(target_os = "espidf")]
                if let Err(e) = crate::state_blob::configure_worker() {
                    let _ = started.send(Err(e));
                    return;
                }
                let worker = std::thread::Builder::new()
                    .name("state-writer".into())
                    .stack_size(16384)
                    .spawn(move || {
                        for job in rx {
                            drop(writer.book.lock().unwrap());
                            let result = write(&state, job.key, &job.data.bytes);
                            let mut b = writer.book.lock().unwrap();
                            for cell in b
                                .slots
                                .iter()
                                .filter_map(Weak::upgrade)
                                .filter(|c| c.revision == job.rev)
                            {
                                let phase = if result.is_ok() { READY } else { REVOKED };
                                let _ = cell.phase.compare_exchange(
                                    WAITING,
                                    phase,
                                    Ordering::AcqRel,
                                    Ordering::Acquire,
                                );
                                cell.wake.wake();
                            }
                            if b.latest.as_ref().is_some_and(|(r, _)| *r == job.rev) {
                                b.latest = None;
                            }
                            b.jobs -= 1;
                            drop(b);
                            drop(job.data);
                            let _ = job.done.send(result);
                        }
                        writer.book.lock().unwrap().phase = Phase::Draining;
                        for key in [Key::Guards, Key::Timeouts] {
                            write(&state, key, &final_state(key)?)?;
                        }
                        Ok::<_, io::Error>(())
                    });
                #[cfg(target_os = "espidf")]
                crate::state_blob::restore_worker();
                let worker = match worker {
                    Ok(w) => w,
                    Err(e) => {
                        let _ = started.send(Err(e));
                        return;
                    }
                };
                let _ = started.send(Ok(()));
                let result = worker
                    .join()
                    .unwrap_or_else(|_| Err(io::Error::other("storage worker panic")));
                #[cfg(target_os = "espidf")]
                crate::state_blob::sample_join();
                let mut ns = cleanup.shared.lock().unwrap();
                if result.is_err() {
                    ns.fail();
                }
                ns.session = None;
                drop(ns);
                drop(cleanup);
                supervisor.book.lock().unwrap().phase = Phase::Closed;
                let _ = closed.send(result);
            })?;
        ready.recv().map_err(io::Error::other)??;
        ns.session = Some(control.clone());
        Ok(Self {
            selecting: Mutex::new(()),
            control,
            sender: Mutex::new(Some(sender)),
            closed: Mutex::new(Some(wait)),
        })
    }
    /// Refuse before creating an upstream GuardMonitor when the registry is full.
    pub fn reserve_selection(&self) -> io::Result<std::sync::MutexGuard<'_, ()>> {
        let lease = self.selecting.try_lock().map_err(|_| full())?;
        let mut b = self.control.book.lock().unwrap();
        if b.phase != Phase::Running {
            return Err(interrupted());
        }
        b.slots.retain(|w| {
            w.upgrade()
                .is_some_and(|c| c.phase.load(Ordering::Acquire) != REVOKED)
        });
        if b.slots.len() == SLOTS {
            return Err(full());
        }
        Ok(lease)
    }
    /// Capture while holding the relevant component lock. No storage access.
    pub fn capture<S: Serialize>(&self, key: Key, value: &S) -> io::Result<Capture> {
        let rev = {
            let mut b = self.control.book.lock().unwrap();
            if b.phase != Phase::Running {
                return Err(interrupted());
            }
            next(&mut b.issued)?
        };
        let budget = self.control.budget.clone();
        budget
            .count
            .fetch_update(Ordering::AcqRel, Ordering::Acquire, |n| {
                (n < BUFFERS).then_some(n + 1)
            })
            .map_err(|_| full())?;
        let mut data = Payload {
            bytes: Vec::new(),
            budget,
        };
        data.bytes = encode(value)?;
        let bytes = data
            .budget
            .bytes
            .fetch_add(data.bytes.capacity(), Ordering::AcqRel)
            + data.bytes.capacity();
        data.budget.peak.fetch_max(bytes, Ordering::Relaxed);
        Ok(Capture {
            domain: Arc::downgrade(&self.control),
            revision: rev,
            key,
            data: Arc::new(data),
        })
    }
    /// Submit outside the source lock. Accepted work always drains.
    pub fn flush(&self, c: Capture) -> io::Result<Completion> {
        Ok(self.submit(c, None)?.1.expect("maintenance job"))
    }
    /// Bind the selected sample/member to a unique operation.
    pub fn operation(
        &self,
        c: Capture,
        sample: &'static str,
        id: serde_json::Value,
    ) -> io::Result<Operation> {
        Ok(self.submit(c, Some((sample, id)))?.0.expect("operation"))
    }
    fn submit(
        &self,
        c: Capture,
        selected: Option<(&'static str, serde_json::Value)>,
    ) -> io::Result<(Option<Operation>, Option<Completion>)> {
        if !c.domain.ptr_eq(&Arc::downgrade(&self.control)) {
            return Err(invalid());
        }
        let sets = if c.key == Key::Guards {
            Some(serde_json::from_slice::<serde_json::Value>(&c.data.bytes)?)
        } else {
            None
        };
        let covers = |sample: &str, id: &serde_json::Value| {
            sets.as_ref().is_some_and(|s| {
                s[sample]["guards"]
                    .as_array()
                    .is_some_and(|g| g.iter().any(|v| v.get("id") == Some(id)))
            })
        };
        if selected.as_ref().is_some_and(|(s, id)| !covers(s, id)) {
            return Err(invalid());
        }
        let mut b = self.control.book.lock().unwrap();
        if b.phase != Phase::Running {
            return Err(interrupted());
        }
        if c.revision <= b.accepted[c.key as usize] {
            return Err(invalid());
        }
        b.slots.retain(|w| {
            w.upgrade()
                .is_some_and(|c| c.phase.load(Ordering::Acquire) != REVOKED)
        });
        if selected.is_some() && b.slots.len() == SLOTS {
            return Err(full());
        }
        let generation = if selected.is_some() {
            next(&mut b.generation)?
        } else {
            0
        };
        let shared = selected
            .as_ref()
            .and_then(|_| b.latest.as_ref())
            .and_then(|(r, w)| w.upgrade().filter(|p| p.bytes == c.data.bytes).map(|_| *r));
        let mut completion = None;
        if shared.is_none() {
            let (done, rx) = oneshot::channel();
            let job = Job {
                key: c.key,
                rev: c.revision,
                data: c.data.clone(),
                done,
            };
            self.sender
                .lock()
                .unwrap()
                .as_ref()
                .ok_or_else(interrupted)?
                .try_send(job)
                .map_err(|_| full())?;
            if c.key == Key::Guards {
                // Writer synchronizes with this withdrawal before entering the medium.
                for cell in b.slots.iter().filter_map(Weak::upgrade) {
                    if !covers(cell.sample, &cell.id)
                        && cell
                            .phase
                            .fetch_update(Ordering::AcqRel, Ordering::Acquire, |s| {
                                (s == WAITING || s == READY).then_some(REVOKED)
                            })
                            .is_ok()
                    {
                        cell.wake.wake();
                    }
                }
                b.latest = Some((c.revision, Arc::downgrade(&c.data)));
            }
            b.jobs += 1;
            b.peak_jobs = b.peak_jobs.max(b.jobs);
            completion = Some(rx);
        }
        b.accepted[c.key as usize] = c.revision;
        let op = selected.map(|(sample, id)| {
            let cell = Arc::new(Cell {
                sample,
                id,
                generation,
                revision: shared.unwrap_or(c.revision),
                phase: WAITING.into(),
                wake: AtomicWaker::new(),
            });
            b.slots.push(Arc::downgrade(&cell));
            b.peak_slots = b.peak_slots.max(b.slots.len());
            Operation(cell)
        });
        Ok((op, completion))
    }
    /// A cloneable memory-only observer.
    pub fn status(&self) -> Status {
        Status(self.control.clone())
    }
    /// Retire in memory and close the input queue. At most one drain waiter.
    pub fn close(&self) -> Option<Completion> {
        self.control.retire();
        self.sender.lock().unwrap().take();
        self.closed.lock().unwrap().take()
    }
}
impl Drop for Coordinator {
    fn drop(&mut self) {
        self.close();
    }
}
fn write(state: &DurableStateMgr, key: Key, bytes: &[u8]) -> io::Result<()> {
    let mut ns = state.lock()?;
    state.owner_epoch(&ns).map_err(io::Error::other)?;
    let staged = stage(Some(&ns.committed), Some((key.name(), bytes)))?;
    if staged != ns.committed {
        ns.persist(staged)?;
    }
    Ok(())
}
