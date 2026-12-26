//! `sg_transport_t` (SimpleGo transport API version 1) on a Tor client.
//!
//! The C table in `sg_transport_tor.c` calls the `sgtor_*` functions below.
//! This file holds the stream semantics of `sg_transport.h`; it knows
//! nothing of Arti. A [`Connector`] opens the byte streams: on the board and
//! in the host twin the Arti connector (`arti.rs`), in the conformance tests
//! a loopback one. Rules, as the header states them:
//!
//! * read() returns as soon as one byte is there; write() may accept fewer
//!   bytes than offered. Zero length returns 0 at once; 0 means nothing else.
//! * Timeouts are relative, measured with `Instant` (the monotonic clock,
//!   `esp_timer` on the ESP32-P4). 0 polls. Above `TIMEOUT_MAX_MS` is an
//!   argument error. A timeout never closes the stream or loses a byte.
//! * shutdown() from any task makes a pending or later read() or write()
//!   return `CLOSED` within `CANCEL_MAX_MS`; it is idempotent and frees
//!   nothing. close() waits for a shutdown() in progress, then frees.
//! * cancel_opens() makes every open() that started before it return
//!   `CANCELLED` within `CANCEL_MAX_MS`, also one that would have succeeded.
//! * A stream the transport ends (circuit lost, Tor stopped) stays
//!   allocated; buffered bytes are read first, then `CLOSED` or `ERR_IO`.
//! * No per-task state: a stream may move between tasks.
//! * Names: a name ending in ".onion" goes to the onion-service client,
//!   anything else (a DNS name or an IPv4 literal) to an exit as text. No
//!   name is ever resolved here.
//! * Isolation: every distinct isolation tuple gets its own group, and the
//!   connector gives every group its own Arti isolation token, so streams
//!   with different tuples never share a circuit; equal tuples may.
//!
//! The waits run on the caller's task against a `Condvar`, in slices of at
//! most `SLICE` so that a deadline is always checked on the monotonic clock,
//! whatever clock the platform's condition variable uses.
use futures::future::BoxFuture;
use futures::io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt};
use serde_json::{Value, json};
use std::collections::{HashMap, VecDeque};
use std::hash::{BuildHasher, Hash, Hasher};
use std::sync::atomic::{AtomicUsize, Ordering::{Relaxed, SeqCst}};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, OnceLock, Weak};
use std::time::{Duration, Instant};

pub const OK: i32 = 0;
pub const TIMEOUT: i32 = -1;
pub const CLOSED: i32 = -2;
pub const ERR_IO: i32 = -3;
pub const ERR_RESOLVE: i32 = -4;
pub const ERR_REFUSED: i32 = -5;
pub const ERR_UNREACHABLE: i32 = -6;
pub const NOT_READY: i32 = -7;
pub const CANCELLED: i32 = -8;
pub const ERR_NOMEM: i32 = -9;
pub const ERR_ARG: i32 = -10;
pub const ERR_INTERNAL: i32 = -11;

pub const TIMEOUT_MAX_MS: u32 = 120_000;
pub const CANCEL_MAX_MS: u32 = 500;

/// Transport states (`sg_transport_state_t`).
pub const STATE_OFF: u32 = 0;
pub const STATE_WAITING_NETWORK: u32 = 1;
pub const STATE_WAITING_TIME: u32 = 2;
pub const STATE_STARTING: u32 = 3;
pub const STATE_READY: u32 = 4;
pub const STATE_FAILED: u32 = 5;

/// Longest single wait on a condition variable.
const SLICE: Duration = Duration::from_millis(50);
/// Bytes received and not yet read by the owner, per stream. The reader stops
/// taking data from the Tor stream above this, so Tor's flow control holds
/// the sender back.
pub const RX_CAP: usize = 32 * 1024;
/// Bytes accepted by write() and not yet handed to the Tor stream.
pub const TX_CAP: usize = 16 * 1024;
/// Largest piece handed to the Tor stream at once (about 8 relay cells).
const TX_CHUNK: usize = 4 * 1024;
/// Isolation groups kept; above this the table starts again (equal tuples
/// then get a new group, which is allowed; different tuples never share one).
const GROUPS_MAX: usize = 1024;

/// Where a stream goes.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Target {
    /// A v3 onion name, lower case, without a trailing dot.
    Onion(String),
    /// A DNS name or an IPv4 literal, sent to the exit as text.
    Exit(String),
}

/// One stream from the connector, and the circuit it runs on (a
/// process-local label such as "Circ 4.1", for the isolation evidence).
pub struct Connected {
    pub stream: Box<dyn ByteStream>,
    pub circuit: Option<String>,
}

pub trait ByteStream: AsyncRead + AsyncWrite + Send + Unpin + 'static {}
impl<T: AsyncRead + AsyncWrite + Send + Unpin + 'static> ByteStream for T {}

/// Opens streams. `group` is the isolation group: streams of different
/// groups must never share a circuit.
pub trait Connector: Send + Sync + 'static {
    fn connect(&self, target: Target, port: u16, group: u64) -> BoxFuture<'static, Result<Connected, i32>>;
    /// #175: as `connect`, counting its tries in `tries`.
    fn connect_counted(&self, target: Target, port: u16, group: u64, tries: Arc<AtomicUsize>) -> BoxFuture<'static, Result<Connected, i32>> {
        tries.store(1, Relaxed);
        self.connect(target, port, group)
    }
    /// #175: what an open to `target` that began at the given time has done so far, for its
    /// row: steps, tries and times only. It must not keep Tor's client.
    fn steps(&self, _target: &Target, _group: u64) -> Option<Steps> { None }
}
/// #175: see [`Connector::steps`].
pub type Steps = Box<dyn Fn(Instant) -> Value + Send>;

/// The isolation tuple of `sg_stream_isolation_t`, compared field by field.
#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
pub struct Isolation {
    pub relay_id: [u8; 32],
    pub purpose: u32,
    pub peer_slot: i16,
    pub slot_generation: u32,
}

// ---------------------------------------------------------------------------
// Global engine: runtime handle, connector, status, counters
// ---------------------------------------------------------------------------

struct Engine {
    rt: tokio::runtime::Handle,
    connector: Arc<dyn Connector>,
}

#[derive(Clone, Debug)]
pub struct Status {
    pub state: u32,
    pub progress: u8,
    pub detail: String,
}

#[derive(Default)]
pub struct Counters {
    pub opens: AtomicUsize,
    pub opened: AtomicUsize,
    pub open_failed: AtomicUsize,
    pub open_timeout: AtomicUsize,
    pub open_cancelled: AtomicUsize,
    pub not_ready: AtomicUsize,
    pub live: AtomicUsize,
    /// #096: of `live`, streams to onion services.
    pub live_onion: AtomicUsize,
    pub ended_by_transport: AtomicUsize,
    pub rx: AtomicUsize,
    pub tx: AtomicUsize,
}

struct Global {
    engine: Mutex<Option<Arc<Engine>>>,
    status: Mutex<Status>,
    cancel_gen: AtomicUsize,
    groups: Mutex<(HashMap<Isolation, u64>, u64)>,
    live: Mutex<Vec<Weak<Shared>>>,
    counters: Counters,
    log: Mutex<Option<Box<dyn Fn(Value) + Send + Sync>>>,
    salt: std::collections::hash_map::RandomState,
}

fn g() -> &'static Global {
    static G: OnceLock<Global> = OnceLock::new();
    G.get_or_init(|| Global {
        engine: Mutex::new(None),
        status: Mutex::new(Status { state: STATE_OFF, progress: 0, detail: "Tor off".into() }),
        cancel_gen: AtomicUsize::new(0),
        groups: Mutex::new((HashMap::new(), 0)),
        live: Mutex::new(Vec::new()),
        counters: Counters::default(),
        log: Mutex::new(None),
        salt: std::collections::hash_map::RandomState::new(),
    })
}

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}

/// Install the stream engine (the lifecycle calls this once the client exists).
pub fn install(rt: tokio::runtime::Handle, connector: Arc<dyn Connector>) {
    *lock(&g().engine) = Some(Arc::new(Engine { rt, connector }));
}

/// #171: device calls that hold the engine, and with it Tor's client.
static HOLDERS: AtomicUsize = AtomicUsize::new(0);
/// Counted from before the engine is taken until after it is let go.
struct Hold(());
fn hold() -> Hold { HOLDERS.fetch_add(1, SeqCst); Hold(()) }
impl Drop for Hold {
    fn drop(&mut self) { HOLDERS.fetch_sub(1, SeqCst); }
}
/// #171: a device call that uses Tor's client itself (not through the engine).
pub fn hold_client() -> impl Drop { hold() }

/// #171: the session's end waits here, after [`uninstall`], until no device call holds
/// the client any more: its last reference stores the Guard state as it goes, and that
/// belongs into the session's last write. False: one still does after `most`; what it
/// stores later is then written at once, and the call itself keeps "stopped" false
/// (`crate::stopped`).
pub fn client_let_go(most: Duration) -> bool {
    let end = Instant::now() + most;
    while HOLDERS.load(SeqCst) != 0 {
        if Instant::now() >= end { return false; }
        std::thread::sleep(Duration::from_millis(2));
    }
    true
}

/// Remove the engine and end every live stream with `CLOSED` (Tor stopped).
/// Opens in progress are cancelled.
pub fn uninstall() {
    *lock(&g().engine) = None;
    cancel_opens();
    end_all(CLOSED);
}

/// End every live stream from the transport side with `code` (`CLOSED` or
/// `ERR_IO`). The owners still call close().
pub fn end_all(code: i32) {
    let live: Vec<Arc<Shared>> = lock(&g().live).iter().filter_map(Weak::upgrade).collect();
    for s in live {
        s.end_by_transport(code);
    }
}

/// #131: after a session has ended, drop what the transport kept of it: the
/// isolation groups (their tuples carry the peers' relay ids) and the entries
/// of streams that no longer exist (each keeps its record's memory). Their
/// blocks go back to the region, where simplego_tor_region_wipe() reaches them.
/// The group counter goes on, so a group number is never given twice in a boot.
pub fn forget_session() {
    let gl = g();
    lock(&gl.groups).0 = HashMap::new();
    let mut live = lock(&gl.live);
    live.retain(|w| w.strong_count() > 0);
    live.shrink_to_fit();
}

pub fn set_status(state: u32, progress: u8, detail: &str) {
    let mut st = lock(&g().status);
    st.state = state;
    st.progress = progress.min(100);
    st.detail = detail.chars().take(63).collect();
}

pub fn status() -> Status {
    lock(&g().status).clone()
}

pub fn counters() -> &'static Counters {
    &g().counters
}

pub fn counters_json() -> Value {
    let c = counters();
    json!({"opens":c.opens.load(Relaxed),"opened":c.opened.load(Relaxed),"open_failed":c.open_failed.load(Relaxed),
           "open_timeout":c.open_timeout.load(Relaxed),"open_cancelled":c.open_cancelled.load(Relaxed),
           "not_ready":c.not_ready.load(Relaxed),"live":c.live.load(Relaxed),"live_onion":c.live_onion.load(Relaxed),
           "ended_by_transport":c.ended_by_transport.load(Relaxed),"rx":c.rx.load(Relaxed),"tx":c.tx.load(Relaxed),
           "groups":lock(&g().groups).0.len(),"streams":streams_json()})
}

/// One row per live stream (#086 D6).
pub fn streams_json() -> Value {
    let live: Vec<Arc<Shared>> = lock(&g().live).iter().filter_map(Weak::upgrade).collect();
    Value::Array(live.iter().map(|s| { let i = lock(&s.m); i.obs.json(&i) }).collect())
}

/// #098: the device's clock for the time a stream opened (ms since boot); 0 without one.
static CLOCK_MS: OnceLock<fn() -> u64> = OnceLock::new();

/// #098: set the device clock (once).
pub fn set_clock(f: fn() -> u64) {
    let _ = CLOCK_MS.set(f);
}

fn now_ms() -> u64 {
    CLOCK_MS.get().map_or(0, |f| f())
}

/// Rows for the run log (the board prints them on UART).
pub fn set_logger(f: Box<dyn Fn(Value) + Send + Sync>) {
    *lock(&g().log) = Some(f);
}

pub fn emit(row: Value) {
    if let Some(f) = lock(&g().log).as_ref() { f(row) }
}

/// A per-process label of an isolation tuple: equal tuples get equal labels,
/// and no relay key appears in the log.
fn label(iso: &Isolation) -> String {
    let mut h = g().salt.build_hasher();
    iso.hash(&mut h);
    format!("{:08x}", h.finish() as u32)
}

/// The relay of a tuple alone, salted the same way (D3: which relay a
/// stream went to, without naming it).
fn relay_label(iso: &Isolation) -> String {
    let mut h = g().salt.build_hasher();
    iso.relay_id.hash(&mut h);
    format!("{:08x}", h.finish() as u32)
}

fn group_of(iso: &Isolation) -> u64 {
    let mut t = lock(&g().groups);
    if let Some(&id) = t.0.get(iso) { return id; }
    if t.0.len() >= GROUPS_MAX { t.0.clear(); }
    t.1 += 1;
    let id = t.1;
    t.0.insert(*iso, id);
    id
}

/// Classify a host name as `sg_transport.h` passes it. `None`: not a usable
/// name (empty, too long, or an onion name that is not v3).
pub fn classify(host: &str) -> Result<Target, i32> {
    if host.is_empty() || host.len() > 255 || host.bytes().any(|b| b <= b' ' || b >= 0x7f) { return Err(ERR_ARG); }
    let lower = host.to_ascii_lowercase();
    let name = lower.strip_suffix('.').unwrap_or(&lower);
    if let Some(label) = name.strip_suffix(".onion") {
        let v3 = label.len() == 56 && label.bytes().all(|b| b.is_ascii_lowercase() || (b'2'..=b'7').contains(&b));
        return if v3 { Ok(Target::Onion(name.to_string())) } else { Err(ERR_UNREACHABLE) };
    }
    if name.is_empty() { return Err(ERR_ARG); }
    Ok(Target::Exit(name.to_string()))
}

// ---------------------------------------------------------------------------
// Streams
// ---------------------------------------------------------------------------

struct Inner {
    rx: VecDeque<u8>,
    /// The receive side ended (`CLOSED` or `ERR_IO`); bytes in `rx` come first.
    rx_end: Option<i32>,
    tx: VecDeque<u8>,
    /// The send side failed or the stream was ended.
    tx_end: Option<i32>,
    shutdown: bool,
    /// Observation (#086 D6): where the bytes of this stream are.
    obs: StreamObs,
}

/// Per-stream observation: counts and ages only, no data, no addresses.
struct StreamObs {
    label: String,
    purpose: u32,
    peer_slot: i16,
    opened: Instant,
    /// Bytes Arti delivered to the reader task, and bytes the owner read.
    arti_rx: usize,
    owner_rx: usize,
    /// Bytes the owner wrote, and bytes the writer task gave to Arti.
    owner_tx: usize,
    arti_tx: usize,
    last_arti_rx: Option<Instant>,
    last_owner_read: Option<Instant>,
    last_owner_write: Option<Instant>,
    /// The reader task waits because the receive buffer is full.
    reader_full: bool,
    /// #175: the owner wrote since the last bytes came.
    asked: bool,
    /// #175: how often the relay answered a write (its first bytes after one).
    answers: u32,
    /// #175: when the second answer came.
    second: Option<Instant>,
}

/// #175: a connection stands once the relay has answered this often. For the messenger:
/// the first answer is the relay's half of the TLS handshake, and the device's own half
/// (most of the computing) follows it; the second is the relay's hello, so its handshake is
/// done; the third answers the login or the first command. Bytes both ways alone would be
/// the middle of the handshake, where #174's connections were lost.
pub const STANDS_ANSWERS: u32 = 3;
/// #175: or this long after the second answer (a messenger that has nothing to ask).
pub const STANDS_AFTER: Duration = Duration::from_secs(10);

/// #175: whether an open stream's connection stands (see [`STANDS_ANSWERS`]).
pub fn a_connection_stands() -> bool {
    let live: Vec<Arc<Shared>> = lock(&g().live).iter().filter_map(Weak::upgrade).collect();
    live.iter().any(|s| {
        let i = lock(&s.m);
        i.rx_end.is_none() && !i.shutdown && i.obs.stands(Instant::now())
    })
}

impl StreamObs {
    fn wrote(&mut self) { self.asked = true; }
    fn got(&mut self) {
        if !std::mem::take(&mut self.asked) { return; }
        self.answers = self.answers.saturating_add(1);
        if self.answers == 2 { self.second = Some(Instant::now()); }
    }
    fn stands(&self, now: Instant) -> bool {
        self.answers >= STANDS_ANSWERS || self.second.is_some_and(|t| now.saturating_duration_since(t) >= STANDS_AFTER)
    }
    fn json(&self, i: &Inner) -> Value {
        let ago = |t: Option<Instant>| t.map(|t| t.elapsed().as_millis() as u64);
        json!({"iso":self.label,"purpose":self.purpose,"peer_slot":self.peer_slot,
               "age_ms":self.opened.elapsed().as_millis() as u64,"rx_buf":i.rx.len(),"tx_buf":i.tx.len(),
               "arti_rx":self.arti_rx,"owner_rx":self.owner_rx,"owner_tx":self.owner_tx,"arti_tx":self.arti_tx,
               "arti_rx_ago_ms":ago(self.last_arti_rx),"owner_read_ago_ms":ago(self.last_owner_read),
               "owner_write_ago_ms":ago(self.last_owner_write),"reader_full":self.reader_full,
               "rx_end":i.rx_end,"tx_end":i.tx_end,"shutdown":i.shutdown})
    }
}

pub struct Shared {
    m: Mutex<Inner>,
    cv: Condvar,
    data: tokio::sync::Notify,
    space: tokio::sync::Notify,
}

impl Shared {
    fn end_by_transport(&self, code: i32) {
        let mut i = lock(&self.m);
        let mut ended = false;
        if i.rx_end.is_none() { i.rx_end = Some(code); ended = true; }
        if i.tx_end.is_none() { i.tx_end = Some(code); ended = true; }
        drop(i);
        if ended { counters().ended_by_transport.fetch_add(1, Relaxed); }
        self.cv.notify_all();
        self.data.notify_one();
        self.space.notify_one();
    }
}

/// The C side's `sg_stream_t`.
pub struct Stream {
    shared: Arc<Shared>,
    tasks: Vec<tokio::task::AbortHandle>,
    /// Held by shutdown() while it runs; close() takes it first (C2).
    gate: Mutex<()>,
    /// #096: the target is an onion service.
    onion: bool,
}

impl Drop for Stream {
    fn drop(&mut self) {
        for t in &self.tasks { t.abort(); }
        counters().live.fetch_sub(1, Relaxed);
        if self.onion { counters().live_onion.fetch_sub(1, Relaxed); }
    }
}

/// Only an orderly end (read returns 0: the relay sent END with reason DONE)
/// is `CLOSED`; every error of a Tor stream (reset, circuit lost) is `ERR_IO`.
fn io_code(_e: &std::io::Error) -> i32 {
    ERR_IO
}

async fn reader(shared: Arc<Shared>, mut r: futures::io::ReadHalf<Box<dyn ByteStream>>) {
    let mut buf = vec![0u8; 4096];
    loop {
        let room = {
            let i = lock(&shared.m);
            if i.shutdown || i.rx_end.is_some() { return; }
            RX_CAP.saturating_sub(i.rx.len())
        };
        if room == 0 {
            lock(&shared.m).obs.reader_full = true;
            shared.space.notified().await;
            lock(&shared.m).obs.reader_full = false;
            continue;
        }
        let want = room.min(buf.len());
        let res = r.read(&mut buf[..want]).await;
        let mut i = lock(&shared.m);
        match res {
            Ok(0) => { i.rx_end.get_or_insert(CLOSED); }
            Ok(n) => {
                i.rx.extend(&buf[..n]);
                i.obs.arti_rx += n;
                i.obs.last_arti_rx = Some(Instant::now());
                i.obs.got();
                counters().rx.fetch_add(n, Relaxed);
            }
            Err(e) => { i.rx_end.get_or_insert(io_code(&e)); }
        }
        let end = i.rx_end.is_some();
        drop(i);
        shared.cv.notify_all();
        if end {
            // A Tor stream ends both ways: later writes report the end too.
            let mut i = lock(&shared.m);
            let code = i.rx_end.unwrap_or(CLOSED);
            i.tx_end.get_or_insert(code);
            drop(i);
            shared.cv.notify_all();
            return;
        }
    }
}

async fn writer(shared: Arc<Shared>, mut w: futures::io::WriteHalf<Box<dyn ByteStream>>) {
    loop {
        let chunk: Vec<u8> = {
            let i = lock(&shared.m);
            if i.shutdown || i.tx_end.is_some() { return; }
            i.tx.iter().take(TX_CHUNK).copied().collect()
        };
        if chunk.is_empty() { shared.data.notified().await; continue; }
        let res = match w.write_all(&chunk).await { Ok(()) => w.flush().await, Err(e) => Err(e) };
        let mut i = lock(&shared.m);
        match res {
            Ok(()) => { i.tx.drain(..chunk.len()); i.obs.arti_tx += chunk.len(); counters().tx.fetch_add(chunk.len(), Relaxed); }
            Err(e) => { i.tx_end.get_or_insert(io_code(&e)); }
        }
        drop(i);
        shared.cv.notify_all();
    }
}

fn deadline(timeout_ms: u32) -> Instant {
    Instant::now() + Duration::from_millis(u64::from(timeout_ms))
}

/// Wait on `cv` until `deadline`, at most one slice. Returns false once the
/// deadline has passed.
fn wait_slice<'a, T>(cv: &Condvar, guard: MutexGuard<'a, T>, deadline: Instant) -> (MutexGuard<'a, T>, bool) {
    let now = Instant::now();
    if now >= deadline { return (guard, false); }
    let d = (deadline - now).min(SLICE);
    let (guard, _) = cv.wait_timeout(guard, d).unwrap_or_else(|p| p.into_inner());
    (guard, true)
}

struct OpenSlot {
    m: Mutex<Option<Result<Connected, i32>>>,
    cv: Condvar,
}

/// open(): `Ok(stream)` or a negative result. Blocks at most `timeout_ms`.
pub fn open(host: &str, port: u16, iso: &Isolation, timeout_ms: u32) -> Result<Box<Stream>, i32> {
    if port == 0 || timeout_ms > TIMEOUT_MAX_MS { return Err(ERR_ARG); }
    let target = classify(host)?;
    let c = counters();
    c.opens.fetch_add(1, Relaxed);
    // #171: before the engine is taken: a cancel between the two was missed, and the
    // open then waited its whole time on a runtime that had ended.
    let epoch = g().cancel_gen.load(SeqCst);
    let held = hold();
    let engine = lock(&g().engine).clone();
    let Some(engine) = engine.filter(|_| status().state == STATE_READY) else {
        c.not_ready.fetch_add(1, Relaxed);
        return Err(NOT_READY);
    };
    let group = group_of(iso);
    let onion = matches!(target, Target::Onion(_));
    let start = Instant::now();
    let end = deadline(timeout_ms);
    let slot = Arc::new(OpenSlot { m: Mutex::new(None), cv: Condvar::new() });
    let steps = engine.connector.steps(&target, group);
    let tries = Arc::new(AtomicUsize::new(0));
    let fut = engine.connector.connect_counted(target, port, group, tries.clone());
    let s2 = slot.clone();
    let task = engine.rt.spawn(async move {
        let r = fut.await;
        *lock(&s2.m) = Some(r);
        s2.cv.notify_all();
    });
    // #171: the waits below need the runtime only. An open kept Tor's client alive here
    // after everything else of a stopped session had let it go.
    let rt = engine.rt.clone();
    drop(engine);
    drop(held);
    let mut guard = lock(&slot.m);
    let outcome = loop {
        if g().cancel_gen.load(Relaxed) != epoch { break Err(CANCELLED); }
        if let Some(r) = guard.take() { break r; }
        let (gd, more) = wait_slice(&slot.cv, guard, end);
        guard = gd;
        if !more {
            if let Some(r) = guard.take() { break r; }
            break Err(TIMEOUT);
        }
    };
    drop(guard);
    // #175: read before anything of the open ends: the step that ran when it did.
    let steps = {
        let mut v = steps.map_or_else(|| json!({}), |f| f(start));
        v["tries"] = json!(tries.load(Relaxed));
        if outcome.is_ok() { if let Some(o) = v.as_object_mut() { o.remove("at"); o.remove("at_ms"); } }
        v
    };
    task.abort();
    // An open that completes after cancel_opens() leaves nothing open.
    let outcome = match outcome {
        Ok(_) if g().cancel_gen.load(Relaxed) != epoch => Err(CANCELLED),
        o => o,
    };
    let ms = start.elapsed().as_millis() as u64;
    match outcome {
        Ok(conn) => {
            let shared = Arc::new(Shared {
                m: Mutex::new(Inner { rx: VecDeque::new(), rx_end: None, tx: VecDeque::new(), tx_end: None, shutdown: false,
                    obs: StreamObs { label: label(iso), purpose: iso.purpose, peer_slot: iso.peer_slot, opened: Instant::now(),
                        arti_rx: 0, owner_rx: 0, owner_tx: 0, arti_tx: 0, last_arti_rx: None, last_owner_read: None,
                        last_owner_write: None, reader_full: false, asked: false, answers: 0, second: None } }),
                cv: Condvar::new(),
                data: tokio::sync::Notify::new(),
                space: tokio::sync::Notify::new(),
            });
            let (r, w) = conn.stream.split();
            let tasks = vec![
                rt.spawn(reader(shared.clone(), r)).abort_handle(),
                rt.spawn(writer(shared.clone(), w)).abort_handle(),
            ];
            {
                let mut live = lock(&g().live);
                live.retain(|w| w.strong_count() > 0);
                live.push(Arc::downgrade(&shared));
            }
            c.opened.fetch_add(1, Relaxed);
            c.live.fetch_add(1, Relaxed);
            if onion { c.live_onion.fetch_add(1, Relaxed); }
            emit(json!({"event":"stream_open","at":now_ms(),"rc":OK,"iso":label(iso),"relay":relay_label(iso),"purpose":iso.purpose,"peer_slot":iso.peer_slot,
                        "group":group,"onion":onion,"circ":conn.circuit,"ms":ms,"steps":steps}));
            Ok(Box::new(Stream { shared, tasks, gate: Mutex::new(()), onion }))
        }
        Err(code) => {
            match code {
                TIMEOUT => c.open_timeout.fetch_add(1, Relaxed),
                CANCELLED => c.open_cancelled.fetch_add(1, Relaxed),
                _ => c.open_failed.fetch_add(1, Relaxed),
            };
            emit(json!({"event":"stream_open","at":now_ms(),"rc":code,"iso":label(iso),"relay":relay_label(iso),"purpose":iso.purpose,"group":group,"onion":onion,"ms":ms,"steps":steps}));
            Err(code)
        }
    }
}

pub fn read(s: &Stream, buf: &mut [u8], timeout_ms: u32) -> i32 {
    if buf.is_empty() { return 0; }
    if timeout_ms > TIMEOUT_MAX_MS { return ERR_ARG; }
    let len = buf.len().min(i32::MAX as usize);
    let end = deadline(timeout_ms);
    let sh = &s.shared;
    let mut i = lock(&sh.m);
    loop {
        if i.shutdown { return CLOSED; }
        if !i.rx.is_empty() {
            let n = len.min(i.rx.len());
            for (d, b) in buf[..n].iter_mut().zip(i.rx.drain(..n)) { *d = b; }
            i.obs.owner_rx += n;
            i.obs.last_owner_read = Some(Instant::now());
            drop(i);
            sh.space.notify_one();
            return n as i32;
        }
        if let Some(code) = i.rx_end { return code; }
        let (gd, more) = wait_slice(&sh.cv, i, end);
        i = gd;
        if !more {
            if i.shutdown { return CLOSED; }
            if !i.rx.is_empty() { continue; }
            if let Some(code) = i.rx_end { return code; }
            return TIMEOUT;
        }
    }
}

pub fn write(s: &Stream, buf: &[u8], timeout_ms: u32) -> i32 {
    if buf.is_empty() { return 0; }
    if timeout_ms > TIMEOUT_MAX_MS { return ERR_ARG; }
    let len = buf.len().min(i32::MAX as usize);
    let end = deadline(timeout_ms);
    let sh = &s.shared;
    let mut i = lock(&sh.m);
    loop {
        if i.shutdown { return CLOSED; }
        if let Some(code) = i.tx_end { return code; }
        let room = TX_CAP.saturating_sub(i.tx.len());
        if room > 0 {
            let n = len.min(room);
            i.tx.extend(&buf[..n]);
            i.obs.owner_tx += n;
            i.obs.last_owner_write = Some(Instant::now());
            i.obs.wrote();
            drop(i);
            sh.data.notify_one();
            return n as i32;
        }
        let (gd, more) = wait_slice(&sh.cv, i, end);
        i = gd;
        if !more {
            if i.shutdown { return CLOSED; }
            if let Some(code) = i.tx_end { return code; }
            if i.tx.len() < TX_CAP { continue; }
            return TIMEOUT;
        }
    }
}

/// End the stream from any task: pending and later reads and writes return
/// `CLOSED`. The Tor stream is ended (its reader and writer are dropped).
pub fn shutdown(s: &Stream) {
    let _gate = lock(&s.gate);
    {
        let mut i = lock(&s.shared.m);
        i.shutdown = true;
    }
    s.shared.cv.notify_all();
    s.shared.data.notify_one();
    s.shared.space.notify_one();
    for t in &s.tasks { t.abort(); }
}

/// Free the stream (owner only). Waits for a shutdown() in progress.
pub fn close(s: Box<Stream>) {
    drop(lock(&s.gate));
    {
        let mut i = lock(&s.shared.m);
        i.shutdown = true;
    }
    s.shared.cv.notify_all();
    drop(s);
}

/// Every open() in progress returns `CANCELLED`; later opens are normal.
pub fn cancel_opens() {
    g().cancel_gen.fetch_add(1, SeqCst);
}

// ---------------------------------------------------------------------------
// C ABI (sg_transport_tor.c builds the sg_transport_t table on these)
// ---------------------------------------------------------------------------

/// # Safety
/// `host` is a NUL-terminated string, `relay_id` points to 32 bytes, `out`
/// is valid for one write. The C side checks the pointers it passes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sgtor_open(host: *const std::ffi::c_char, port: u16, relay_id: *const u8, purpose: u32,
                                    peer_slot: i16, slot_generation: u32, timeout_ms: u32,
                                    out: *mut *mut Stream) -> i32 {
    if out.is_null() { return ERR_ARG; }
    unsafe { *out = std::ptr::null_mut() };
    if host.is_null() || relay_id.is_null() { return ERR_ARG; }
    let Ok(host) = (unsafe { std::ffi::CStr::from_ptr(host) }).to_str() else { return ERR_ARG };
    let mut id = [0u8; 32];
    id.copy_from_slice(unsafe { std::slice::from_raw_parts(relay_id, 32) });
    let iso = Isolation { relay_id: id, purpose, peer_slot, slot_generation };
    // #167: after a stop refused before anything of Tor's heap is used.
    let Some(_call) = crate::stopped::call() else { return NOT_READY };
    match std::panic::catch_unwind(|| open(host, port, &iso, timeout_ms)) {
        Ok(Ok(s)) => { unsafe { *out = Box::into_raw(s) }; OK }
        Ok(Err(code)) => code,
        Err(_) => ERR_INTERNAL,
    }
}

/// # Safety
/// `s` came from `sgtor_open` and is not closed; `buf` holds `len` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sgtor_read(s: *mut Stream, buf: *mut u8, len: usize, timeout_ms: u32) -> i32 {
    if s.is_null() { return ERR_ARG; }
    if len == 0 { return 0; }
    if buf.is_null() { return ERR_ARG; }
    read(unsafe { &*s }, unsafe { std::slice::from_raw_parts_mut(buf, len) }, timeout_ms)
}

/// # Safety
/// As `sgtor_read`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sgtor_write(s: *mut Stream, buf: *const u8, len: usize, timeout_ms: u32) -> i32 {
    if s.is_null() { return ERR_ARG; }
    if len == 0 { return 0; }
    if buf.is_null() { return ERR_ARG; }
    write(unsafe { &*s }, unsafe { std::slice::from_raw_parts(buf, len) }, timeout_ms)
}

/// # Safety
/// `s` is NULL or a stream that close() has not freed yet (the core's
/// registry guarantees this).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sgtor_shutdown(s: *mut Stream) {
    // #167: never beside a wipe (dropping the tasks' work frees blocks).
    if !s.is_null() { let _call = crate::stopped::call_always(); shutdown(unsafe { &*s }) }
}

/// # Safety
/// `s` is NULL or a stream from `sgtor_open`; it is invalid afterwards.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sgtor_close(s: *mut Stream) {
    // #167: the stream's blocks are Tor's: freed also after a stop, never beside a wipe.
    if !s.is_null() { let _call = crate::stopped::call_always(); close(unsafe { Box::from_raw(s) }) }
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_cancel_opens() {
    cancel_opens()
}

/// # Safety
/// `state` and `progress` are valid for one write, `detail` for `cap` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sgtor_status(state: *mut u32, progress: *mut u8, detail: *mut std::ffi::c_char, cap: usize) {
    // #167: read in place (a copy of the text allocated in Tor's heap at every
    // poll, also after a stop and beside a wipe).
    let st = lock(&g().status);
    if !state.is_null() { unsafe { *state = st.state } }
    if !progress.is_null() { unsafe { *progress = if st.state == STATE_STARTING { st.progress } else { 0 } } }
    if !detail.is_null() && cap > 0 {
        let b = st.detail.as_bytes();
        let n = b.len().min(cap - 1);
        unsafe {
            std::ptr::copy_nonoverlapping(b.as_ptr(), detail as *mut u8, n);
            *detail.add(n) = 0;
        }
    }
}
