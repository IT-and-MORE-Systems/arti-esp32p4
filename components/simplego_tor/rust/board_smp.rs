//! Device lifecycle of the SimpleGo Tor transport on the ESP32-P4 (#086,
//! #092, LAB ONLY): `simplego_tor_start/stop/network_changed` (simplego_tor.h).
//!
//! `sgtor_service_start` spawns the "tor" thread. #092 (the desk image): Tor
//! establishes the wall clock itself, without the PC and without any clearnet
//! time service (the #090 rule, `clock.rs`), and hands it to the core:
//!
//! 1. opens the durable Guard state (never provisions on its own: a board
//!    without one stays FAILED until `sgtor_service_start_cold`), reads the
//!    stored floor and preloads the newest directory slot,
//! 2. the clock (status WAITING_TIME): the provisional clock is the floor (or
//!    the RTC after a soft reset, lifted to the floor). Warm start: the client
//!    is constructed on a runtime whose wall clock is that floor, and its own
//!    channel manager opens the channels to the stored primary Guards; their
//!    authenticated NETINFO times are the samples, fallback directories only
//!    fill up to three (`timesync::probe_guards`). Cold start: the #090 probe
//!    of fallback directories. On an accepted median the platform clock, libc
//!    and the core (`sg_time_set`, SG_TIME_SRC_TOR_VERIFIED) are set; then Arti
//!    bootstraps (STARTING with progress, or WAITING_NETWORK without a link),
//! 3. the estimate must lie inside the verified consensus window; then the
//!    Arti connector is installed with a gate that checks the window again for
//!    every stream, and the status is READY,
//! 4. keeps the directory snapshot thread (every newer consensus is saved, the
//!    one of the bootstrap too; the stored floor rises only with a save), the
//!    update watcher, the clock re-estimate every 3 h (`timesync::reestimate`,
//!    slewed, never below the floor), clock and resource rows, until
//!    `sgtor_service_stop`.
//!
//! Stop ends every stream (`CLOSED`), cancels opens, saves nothing new,
//! flushes the Guard state and drops the client and its runtime.
use super::arti::ArtiConnector;
use super::status as st;
use super::transport as t;
use crate::board::{self, Board};
use crate::{alloc, client, clock, dirflash, live, timesync, warm, wire};
use serde_json::{Value, json};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::Relaxed};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant, UNIX_EPOCH};
use tor_rtcompat::tokio::{PlatformTime, Source};

unsafe extern "C" {
    /// #092: readings the device took at boot, advanced to now: the RTC after a
    /// soft reset with power on (0 = none) and a laboratory start time (0 = none).
    fn desk_start_readings(rtc_ms: *mut i64, lab_ms: *mut i64);
    /// #092: the Tor-verified wall clock for libc and the core (sg_time_set with
    /// SG_TIME_SRC_TOR_VERIFIED).
    fn simplego_tor_clock_set(ms: i64);
    /// #097: time since boot, microseconds.
    fn esp_timer_get_time() -> i64;
}

/// #097: milliseconds since boot.
fn boot_ms() -> i64 { (unsafe { esp_timer_get_time() }) / 1000 }

/// #097: the session's steps (name, ms since boot), for the profile row.
static STEPS: Mutex<Vec<(&'static str, i64)>> = Mutex::new(Vec::new());
/// #102: the steps large blocks are counted under (index = tag in `mem_tor`).
const STEP_TAGS: &[&str] = &["boot", "hw_start", "preload_start", "preload_end", "session", "state_open", "dir_load_start",
    "dir_load_end", "client_built", "clock_accepted", "dir_joined", "bootstrap_start", "bootstrap_end", "tor_ready",
    "warmup_start", "warmup_end"];
fn step(name: &'static str) {
    lock(&STEPS).push((name, boot_ms()));
    if let Some(i) = STEP_TAGS.iter().position(|n| *n == name) { crate::alloc::set_step(i as u8); }
}

/// #102 lab: the Tor side's memory as one row: Rust heap (current, peak), the
/// C heap of the archive (current, peak), large blocks live now, and the 10
/// largest blocks live at the peak with the step they were made in.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_mem_row(tag: *const std::ffi::c_char) {
    let _call = crate::stopped::call_always();
    let tag = if tag.is_null() { "" } else { unsafe { std::ffi::CStr::from_ptr(tag) }.to_str().unwrap_or("") };
    let h = crate::alloc::heap();
    let c = board::c_heap();
    let (n, bytes) = crate::alloc::live_large();
    let (top, level, lost) = crate::alloc::peak_top();
    let top: Vec<Value> = top.iter().map(|(sz, st)| json!([sz, STEP_TAGS.get(*st as usize).copied().unwrap_or("?")])).collect();
    // #113: Tor's heap outside the region (now, peak since the start) and the region's (live, refused).
    let (nn, np, al, ar) = crate::alloc::normal();
    svc().sink.emit(json!({"event":"mem_tor","tag":tag,"ms":boot_ms(),"heap":[h.current,h.peak],"blocks":[h.blocks,h.blocks_peak],
        "c_heap":[c.0,c.1],"live_large":[n,bytes],"peak_top":top,"peak_top_level":level,"large_untracked":lost,
        "normal":[nn,np],"arena":[al,ar],"save_checks":warm::save_checks(),"place_idle":crate::alloc::save_place::idle(),
        // #130: the one region (all of Tor) and what of Tor is outside it.
        "region":crate::alloc::region_row()}));
}

/// #102 lab: a directory update now: an ordinary one (a diff when possible)
/// or, with `full`, the whole consensus (tor-dirmgr's lab switches).
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_dir_update(full: bool) {
    let _call = crate::stopped::call_always();
    if full { arti_client::lab_observe::dir::force_full_update() } else { arti_client::lab_observe::dir::force_update() }
    svc().sink.emit(json!({"event":"dir_update_asked","full":full,"ms":boot_ms()}));
}

/// #097: the profile of the directory work and the session's steps, as one row
/// (counts and times only).
fn prof_row(tag: &str) -> Value {
    use arti_client::lab_observe::prof;
    let now = boot_ms();
    let parts: Vec<Value> = prof::snapshot().into_iter()
        .map(|(n, ns, calls, bytes)| json!([n, (ns / 100_000) as f64 / 10.0, calls, bytes])).collect();
    let marks: Vec<Value> = prof::marks().into_iter()
        .map(|(n, age)| json!([n, now - age.as_millis() as i64])).collect();
    let steps: Vec<Value> = lock(&STEPS).iter().map(|(n, ms)| json!([n, ms])).collect();
    // #099: directory requests [kind, encoding, status, start ms since boot,
    // headers ms, body ms, decode ms, wire bytes, out bytes] and timeline events
    // [name, ms since boot, a, b].
    let reqs: Vec<Value> = prof::reqs().into_iter().map(|(r, age)| json!([r.kind, r.enc, r.status,
        now - age.as_millis() as i64, r.headers_ms, r.body_ms, r.decode_ms, r.wire, r.out])).collect();
    let events: Vec<Value> = prof::events().into_iter()
        .map(|(n, age, a, b)| json!([n, now - age.as_millis() as i64, a, b])).collect();
    json!({"event":"prof","tag":tag,"ms":now,"parts":parts,"marks":marks,"steps":steps,"reqs":reqs,"events":events})
}

/// #097 lab: every known-answer vector through the crypto engines, their
/// timing and state (console "torhw"; runs on the console's job worker).
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_hw_row() { let _call = crate::stopped::call_always(); svc().sink.emit(super::hw::report()); }

/// #097 lab: the profile row now (console "torprof").
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_prof_row() { let _call = crate::stopped::call_always(); svc().sink.emit(prof_row("asked")); }

const SOCKET_SLOTS: usize = 8;
/// #106: the stack of each of the runtime's threads (PSRAM), and the PSRAM the
/// runtime needs free to start: two workers, two blocking threads, a margin.
const RUNTIME_STACK: usize = 200 * 1024;
// #115: the thread stacks stay as they were. Sized from FreeRTOS's high-water
// marks (touched bytes) they failed: tor-dirpre at 16 KiB hit the stack guard
// (its stack pointer went past 17.8 KB while only 6,804 B had been touched), so
// those marks understate the need. See 115-load-download-results.md.
const STACK_MAIN_48: usize = 48 * 1024;
const STACK_DIRPRE_48: usize = 48 * 1024;
const STACK_DIRSNAP_48: usize = 48 * 1024;
// #133 (lab, Kconfig SIMPLEGO_TOR_STACKS_133, off by default): the larger of
// twice #132's high-water mark and #115's ratio (17.8 KB reached against a
// 6,804 B mark: 2.62 times), rounded up to 4 KiB, never below 12 KiB.
// tor-main 6,092 B -> 16 KiB, tor-dirpre 13,976 B -> 36 KiB, tor-dirsnap
// 13,820 B -> 36 KiB. The runtime's 200 KiB stays.
// #135: tor-main 20 KiB: #134's mark 6,112 B x 2.62 = 16,013 B was 2 % under
// 16 KiB; 20 KiB leaves 4.4 KB (22 %) above it.
const STACK_MAIN_133: usize = 20 * 1024;
const STACK_DIRPRE_133: usize = 36 * 1024;
const STACK_DIRSNAP_133: usize = 36 * 1024;
unsafe extern "C" {
    fn sgtor_stacks_133() -> i32;
    /// #145: the calling thread's activity for the region's labels (sg_tor_arena.c; a no-op without labels).
    fn sgtor_label_set(a: u8) -> u8;
    /// #156: simplego_tor_stopped() and the wipe ask the Rust side (sg_tor_arena.c).
    fn sgtor_set_stopped_probe(f: extern "C" fn(*mut u32, usize) -> u32);
    /// #167: the wipe holds the device's calls into Tor off while it runs.
    fn sgtor_set_wipe_hold(f: extern "C" fn(bool) -> bool);
}
fn stacks_133() -> bool { unsafe { sgtor_stacks_133() != 0 } }

fn stack_main() -> usize { if stacks_133() { STACK_MAIN_133 } else { STACK_MAIN_48 } }

fn stack_dirpre() -> usize { if stacks_133() { STACK_DIRPRE_133 } else { STACK_DIRPRE_48 } }

fn stack_dirsnap() -> usize { if stacks_133() { STACK_DIRSNAP_133 } else { STACK_DIRSNAP_48 } }
const RUNTIME_ROOM: i64 = (4 * RUNTIME_STACK + 512 * 1024) as i64;
const MEMORY_MAX: usize = 8 * 1024 * 1024;
/// Shortest time between two snapshot saves of one session (#084: flash wear).
/// A new consensus comes about once an hour.
const DIR_INTERVAL: Duration = Duration::from_secs(600);
/// #120: with a region these no longer apply: the save's working memory comes
/// from the region's idle text place (`alloc::save_place`). Kept for a device
/// without a region.
/// #114/#130: the memory filter before a save check: `warm::save_room`
/// (#135: moved there with its figures, host-tested; with one region the
/// largest block it asks for is 256 KiB since #133's pieces and chunks).
const RES_INTERVAL: Duration = Duration::from_secs(60);
/// #092: the clock is re-estimated from Arti's channels this often.
const REESTIMATE: Duration = Duration::from_secs(3 * 3600);
/// A failed estimate is tried again after this pause (fail closed meanwhile).
const RETRY: Duration = Duration::from_secs(60);

struct Running {
    stop: Arc<AtomicBool>,
    thread: std::thread::JoinHandle<()>,
}

struct Svc {
    running: Mutex<Option<Running>>,
    link: Arc<wire::Link>,
    wire: Arc<wire::Counters>,
    sink: Arc<dyn client::Sink>,
    /// Set while a client exists: D4 checks use it.
    client: Mutex<Option<Arc<arti_client::TorClient<live::LiveRuntime>>>>,
    /// #092: the clock of the running session.
    clock: Mutex<Option<Arc<Mutex<clock::TrustedClock>>>>,
}

fn svc() -> &'static Svc {
    static S: OnceLock<Svc> = OnceLock::new();
    S.get_or_init(|| {
        let link = wire::Link::new(false);
        let wire = Arc::new(wire::Counters::default());
        let sink: Arc<dyn client::Sink> = Arc::new(Board { wire: wire.clone(), link: link.clone(), start: Instant::now() });
        Svc { running: Mutex::new(None), link, wire, sink, client: Mutex::new(None), clock: Mutex::new(None) }
    })
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}

/// #092 lab: re-estimate at the next tick instead of after 3 h (console "reest").
// #158: threads lowered to the idle priority (the snapshot/save thread, the
// store's load at a start) register their FreeRTOS task while they run. A stop
// raises them to Tor's priority, so that a save reaches its next chunk and ends
// although a load holds the CPU (#157: under the #115 load the save at priority
// 0 saw the stop 1.8 s late, the stop took 4.8 s).
unsafe extern "C" {
    fn sgtor_task_current() -> *mut core::ffi::c_void;
    fn sgtor_task_raise(task: *mut core::ffi::c_void) -> u32;
}
static LOWERED: Mutex<Vec<usize>> = Mutex::new(Vec::new());
/// Set at a stop until the next start: a thread that lowers itself meanwhile stays up.
static STOPPING: AtomicBool = AtomicBool::new(false);
struct Lowered(usize);
/// Lower this thread to the idle priority (as `tor_lower_priority`), registered
/// until the guard drops (the thread's last act before it ends).
fn lower_here() -> Lowered {
    let h = unsafe { sgtor_task_current() } as usize;
    let mut l = lock(&LOWERED);
    if !STOPPING.load(Relaxed) { unsafe { board::tor_lower_priority() }; }
    l.push(h);
    Lowered(h)
}
impl Drop for Lowered {
    fn drop(&mut self) {
        let mut l = lock(&LOWERED);
        if let Some(i) = l.iter().position(|&x| x == self.0) { l.swap_remove(i); }
    }
}
/// Raise every registered thread to Tor's priority (under the lock: a task in
/// the list has not passed its guard's drop, so it still exists).
fn raise_lowered() -> usize {
    let l = lock(&LOWERED);
    let prio: Vec<u32> = l.iter().map(|&h| unsafe { sgtor_task_raise(h as *mut core::ffi::c_void) }).collect();
    // #160: the priority each raised task has right after the stop's raise (tor_stop row).
    #[cfg(feature = "lab")]
    {
        let mut p = lock(&RAISED_PRIO);
        if p.is_empty() { *p = prio; }
    }
    #[cfg(not(feature = "lab"))]
    drop(prio);
    l.len()
}
/// #160: priorities of the tasks the last raise found (in order of registration).
#[cfg(feature = "lab")]
static RAISED_PRIO: Mutex<Vec<u32>> = Mutex::new(Vec::new());
/// #160: the save's longest stretches between two looks at the stop, per part,
/// the looks, and at the last stop the ms until the save saw it and the part.
#[cfg(feature = "lab")]
fn save_gaps() -> Value {
    let (max, looks, stop) = arti_client::lab_observe::prof::savegap::stats();
    let names = arti_client::lab_observe::prof::savegap::NAMES;
    let parts: serde_json::Map<String, Value> = names.iter().zip(max).map(|(n, v)| ((*n).to_string(), json!(v))).collect();
    json!({"max_ms":parts,"looks":looks,
           "stop_seen_ms":if stop[0] == u32::MAX { json!(null) } else { json!(stop[0]) },
           "stop_part":names.get(stop[1] as usize).copied()})
}
/// #158 LAB: when each step of a stop ended, in ms from the stop's call
/// (loop left, save told and raised, state flushed, save thread joined,
/// stopping row, owner dropped, client dropped, task done, runtime shut down,
/// thread end). u32::MAX: not reached.
#[cfg(feature = "lab")]
static STOP_AT: Mutex<Option<Instant>> = Mutex::new(None);
#[cfg(feature = "lab")]
static STOP_STEPS: [std::sync::atomic::AtomicU32; 10] = [const { std::sync::atomic::AtomicU32::new(u32::MAX) }; 10];
#[cfg(feature = "lab")]
fn stop_step(i: usize) {
    if let Some(t0) = *lock(&STOP_AT) { STOP_STEPS[i].store(t0.elapsed().as_millis().min(u32::MAX as u128 - 1) as u32, Relaxed); }
}
#[cfg(feature = "lab")]
fn stop_steps() -> Value { json!(STOP_STEPS.iter().map(|a| { let v = a.load(Relaxed); if v == u32::MAX { -1 } else { i64::from(v) } }).collect::<Vec<_>>()) }
#[cfg(not(feature = "lab"))]
#[inline(always)]
fn stop_step(_i: usize) {}

/// #169: runs `f` when dropped.
struct OnDrop<F: FnMut()>(F);
impl<F: FnMut()> Drop for OnDrop<F> { fn drop(&mut self) { (self.0)() } }
fn scopeguard<F: FnMut()>(f: F) -> OnDrop<F> { OnDrop(f) }
/// #169: the save thread's look at a stop between its steps.
fn saver_stopped() -> bool {
    #[cfg(feature = "lab")]
    if arti_client::lab_observe::prof::stoptrace::off() & 4 != 0 { return false; }
    arti_client::lab_observe::prof::cancel::is_set()
}

/// #158: the body decoder's read-back cache once a directory is live (a
/// refresh's full consensus next to the directory in use; 2 MiB at a start).
const REFRESH_BODY_CACHE: usize = arti_client::lab_observe::dir::REFRESH_BODY_CACHE;

/// #158 LAB: the next check of the snapshot thread saves the directory in use
/// as a new generation (forced: also when it is not newer than the stored one).
#[cfg(feature = "lab")]
static LAB_SAVE_NOW: AtomicBool = AtomicBool::new(false);
/// #172 LAB: the state's flash writes when the stop was set (row `state_last`, `since_stop`).
#[cfg(feature = "lab")]
static WRITES_AT_STOP: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
/// #172 LAB: the next saves raise the floor with the slot, as 0.161.0 did.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_floor161(on: bool) {
    crate::warm::FLOOR_161.store(on, Relaxed);
    svc().sink.emit(json!({"event":"floor_161_switch","on":on}));
}

/// #175 LAB: 0/1: the refresh's hold off/on (from the next start); 2: the next start's
/// refresh is due at once; 3/4: saves leave the stored clock floor / raise it again;
/// 5: whether a save runs now; 6/7: from the next start on Arti's circuit times are as on a
/// new device (the stored ones are not touched) / the stored ones again; 8: the next answer
/// of an onion service is dropped; 9/10: the answer's wait as in stock Arti / as built.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_175(what: u32) {
    match what {
        0 | 1 => arti_client::lab_observe::dir::first::set_off(what == 0),
        2 => arti_client::lab_observe::dir::set_due_now(true),
        3 | 4 => crate::warm::FLOOR_STAYS.store(what == 3, Relaxed),
        6 | 7 => arti_client::lab_observe::prof::hs175::set_unlearned(what == 6),
        8 => arti_client::lab_observe::prof::hs175::set_drop_answer(),
        9 | 10 => arti_client::lab_observe::prof::hs175::set_stock_wait(what == 9),
        _ => {
            let saving = arti_client::lab_observe::dir::dirclient_card::gate::phase_counts()[5] == 1;
            svc().sink.emit(json!({"event":"save_state","saving":saving,"ms":boot_ms()}));
            return;
        }
    }
    svc().sink.emit(json!({"event":"lab_175","what":what}));
}

// #175 (sg_tor_arena.c): the region's largest free blocks.
unsafe extern "C" { fn sgtor_region_free_top(out: *mut u32, max: usize) -> usize; }
/// #175: whether all blocks of a save have a place in the region now (one region only).
fn save_fits_now() -> bool {
    if !crate::alloc::one::on() { return true; }
    let mut top = [0u32; warm::SAVE_FREE_TOP];
    // SAFETY: `top` holds that many entries.
    let n = unsafe { sgtor_region_free_top(top.as_mut_ptr(), top.len()) };
    warm::save_fits(&top[..n.min(top.len())])
}

// #169 (sg_tor_reap.c): frees the threads of Tor that have ended.
unsafe extern "C" { fn sgtor_threads_reap() -> u32; }

/// #169 LAB: stop place `p` (`stoptrace::at`) reached after `skip` passes.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_aim(p: u8, skip: u32) { arti_client::lab_observe::prof::stoptrace::aim(p, skip); }
/// #169 LAB: whether it was.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_aim_hit() -> bool { arti_client::lab_observe::prof::stoptrace::hit() }
/// #169 LAB: parts of the fix switched off for a comparison (1 looks, 4 wakes;
/// 2 is the C side's thread freeing).
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_stop_off(bits: u8) { arti_client::lab_observe::prof::stoptrace::set_off(bits); }
/// #169 LAB: the work that ran across the last stop, as JSON into `out` (no heap
/// of Tor's is kept); called once Tor has stopped.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_stop_trace(out: *mut u8, n: usize) -> usize {
    let _call = crate::stopped::call_always();
    let s = json!(arti_client::lab_observe::prof::stoptrace::rows()).to_string();
    if out.is_null() || s.len() >= n { return 0; }
    // SAFETY: the caller gives room for n bytes.
    unsafe { std::ptr::copy_nonoverlapping(s.as_ptr(), out, s.len()); *out.add(s.len()) = 0; }
    s.len()
}
/// #170 LAB: the longest run of each piece of Tor's work since the last call, in one
/// row (`torlongest`); the first call also begins the timing of Arti's tasks.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_longest() {
    let _call = crate::stopped::call_always();
    use arti_client::lab_observe::prof::stoptrace;
    let _ = tor_rtcompat::lab_poll::HOOK.set(stoptrace::polled);
    let mut v = stoptrace::take_longest();
    v.sort_by(|a, b| b.1.cmp(&a.1));
    for part in v.chunks(6) { svc().sink.emit(json!({"event":"longest","rows":part})); }
}
#[cfg(feature = "lab")]
use arti_client::lab_observe::prof::stoptrace::scope as stop_scope;
#[cfg(not(feature = "lab"))]
fn stop_scope(_: &'static str) {}
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_save_now() {
    let _call = crate::stopped::call_always();
    LAB_SAVE_NOW.store(true, Relaxed);
    svc().sink.emit(json!({"event":"dir_save_asked","forced":true,"ms":boot_ms()}));
}

/// #161 lab: console `zstdtest`: the synthetic x-zstd frame in the image
/// (`crate::zst161`, made on the PC from synthetic text) is written to the
/// card and decoded through the consensus path's card decoder (`dirzst`
/// thread, body file, bounded read-back cache), fed in 32 KiB pieces at most
/// 256 KiB ahead of the decoder. Row `zstd_selftest`: the region's peak and
/// lowest largest free block while it ran (sampled every 10 ms), time, card
/// figures and whether the decoded text's SHA3-256 and length match.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_zstd_selftest() {
    svc().sink.emit(json!({"event":"zstd_selftest_asked","ms":boot_ms()}));
    if std::thread::Builder::new().name("zsttest".into()).stack_size(16 * 1024).spawn(zstd_selftest).is_err() {
        svc().sink.emit(json!({"event":"zstd_selftest","ok":false,"error":"no thread"}));
    }
}

#[cfg(feature = "lab")]
fn zstd_selftest() {
    use arti_client::lab_observe::dir::{dirclient, dirclient_card as card, dirclient_zstd as zs};
    let sink = &svc().sink;
    let Some((len, sha, frame)) = crate::zst161::parts() else {
        sink.emit(json!({"event":"zstd_selftest","ok":false,"error":"no frame in the image"}));
        return;
    };
    let path = std::path::Path::new(SD_FOLDER).join("zst161.bin");
    let t_w = Instant::now();
    let wrote = (|| -> std::io::Result<()> {
        let f = std::fs::File::create(&path)?;
        let mut w = card::CardWriter::new(f, false)?;
        std::io::Write::write_all(&mut w, frame)?;
        w.finish()?;
        Ok(())
    })();
    let write_ms = t_w.elapsed().as_millis() as u64;
    if let Err(e) = wrote {
        let _ = std::fs::remove_file(&path);
        sink.emit(json!({"event":"zstd_selftest","ok":false,"error":format!("write: {e}")}));
        return;
    }
    // The region while it runs: highest use, lowest free and largest free block.
    let (free0, rlen) = alloc::one::free_and_len();
    let largest0 = alloc::largest_free();
    let done = Arc::new(AtomicBool::new(false));
    let mins = Arc::new([AtomicUsize::new(free0), AtomicUsize::new(largest0)]);
    let sampler = {
        let (done, mins) = (Arc::clone(&done), Arc::clone(&mins));
        std::thread::Builder::new().name("zstsamp".into()).stack_size(8 * 1024).spawn(move || {
            while !done.load(Relaxed) {
                let (f, _) = alloc::one::free_and_len();
                mins[0].fetch_min(f, Relaxed);
                mins[1].fetch_min(alloc::largest_free(), Relaxed);
                std::thread::sleep(Duration::from_millis(10));
            }
        }).ok()
    };
    let cache = card::cache();
    let c0 = card::Counters::now();
    let t = Instant::now();
    let r = dirclient::zstd_file_through_card(&path, (16 << 20) - 1, 256 * 1024);
    let ms = t.elapsed().as_millis() as u64;
    let io = card::Counters::now().since(&c0);
    done.store(true, Relaxed);
    if let Some(h) = sampler { let _ = h.join(); }
    let (free_min, largest_min) = (mins[0].load(Relaxed), mins[1].load(Relaxed));
    let (st, dec_ms, dec_ok) = zs::last()[0];
    let (ok, digest_match, out, wire, err) = match &r {
        Ok((f, wire)) => (true, f.whole == sha && f.len == len, f.len, *wire, None),
        Err(e) => (false, false, 0, 0, Some(e.clone())),
    };
    drop(r); // the body file goes
    let _ = std::fs::remove_file(&path);
    sink.emit(json!({"event":"zstd_selftest","ok":ok,"digest_match":digest_match,"error":err,
        "text":len,"out":out,"frame":frame.len(),"wire_fed":wire,"write_ms":write_ms,"ms":ms,"decode_ms":dec_ms,"decode_ok":dec_ok,
        "region_len":rlen,"used_before":rlen.saturating_sub(free0),"used_peak":rlen.saturating_sub(free_min),
        "peak_rise":free0.saturating_sub(free_min),"largest_free_before":largest0,"largest_free_min":largest_min,
        "cache":cache,"window":st.window,"blocks":st.blocks,"rollovers":st.rollovers,"fetches":st.fetches,
        "fetched":st.fetched,"max_offset":st.max_offset,"read_back":st.read_back,"input":st.input,
        "card":{"write_ms":io.write_us / 1000,"write_kb":io.write_kb,"writes":io.writes,"read_ms":io.read_us / 1000,
                "read_kb":io.read_kb,"reads":io.reads,"sync_ms":io.sync_us / 1000},
        "counts":[zs::COUNTS[0].load(Relaxed),zs::COUNTS[1].load(Relaxed),zs::COUNTS[2].load(Relaxed)],
        "c_heap":alloc::c_heap_now(),"t_ms":boot_ms()}));
}

static REEST_NOW: AtomicBool = AtomicBool::new(false);
/// #092: connects of Tor (relays only) at the moments of a start.
static CONNECTS_AT_SET: AtomicUsize = AtomicUsize::new(0);
static CONNECTS_AT_READY: AtomicUsize = AtomicUsize::new(0);
/// #096 lab: the next session starts without the stored directory (it is read
/// and kept in flash, but not given to Arti). Set by the device before the start.
static IGNORE_DIR: AtomicBool = AtomicBool::new(false);
/// #103: where the directory slots live: 0 the tor_dir flash partition, 1 two
/// files on the SD card (`/sdcard/tor`), 2 nowhere (the card is missing or
/// unreadable: the directory lives in memory only). The Guard state never
/// leaves the internal NVS.
static DIR_STORE: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(0);
const SD_FOLDER: &str = "/sdcard/tor";

/// #103: choose the directory store before the preload (see `DIR_STORE`).
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_dir_store(kind: u8) { DIR_STORE.store(kind.min(2), Relaxed); }

/// #105: the directory store (production name of `sgtor_lab_dir_store`): 0 the
/// `tor_dir` flash partition, 1 two files in `/sdcard/tor`, 2 memory only. Set
/// before the start. With 1, a missing or unreadable card means memory only (a
/// cold start from the network), never a wait.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_set_dir_store(kind: u8) { DIR_STORE.store(kind.min(2), Relaxed); }

/// #153: starts whose card folder could not be opened (each such start ran
/// with the directory in memory only).
static CARD_OPEN_FAILED: AtomicUsize = AtomicUsize::new(0);
/// #153: whether this start's store is the card (its folder opened).
static CARD_THIS_START: AtomicBool = AtomicBool::new(false);

/// #103: the slot device for the chosen store; files that cannot be opened mean
/// memory only. #153: for this start only: the next start tries the card again
/// (before, one failed open made every later start of the boot memory only, so
/// a cold consensus was decoded in RAM, one block of about 3.6 MB, instead of
/// to the card (#122); on the Phone's fragmented region that block was refused
/// and the start ended with BLOCKED 6).
fn slots() -> Arc<dyn dirflash::Flash> {
    CARD_THIS_START.store(false, Relaxed);
    match DIR_STORE.load(Relaxed) {
        0 => Arc::new(dirflash::Board),
        1 => match dirflash::FileSlots::open(std::path::Path::new(SD_FOLDER)) {
            Ok(f) => { CARD_THIS_START.store(true, Relaxed); Arc::new(f) }
            Err(_) => { CARD_OPEN_FAILED.fetch_add(1, Relaxed); Arc::new(dirflash::NoSlots) }
        },
        _ => Arc::new(dirflash::NoSlots),
    }
}

/// #103: a ceiling for Tor's heap during the start, in bytes (0: none). Set it
/// before the preload. Crossing it stops the start with BLOCKED (memory).
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_set_start_ceiling(bytes: u32) { crate::alloc::set_ceiling(bytes as usize); }

/// #103: free every buffer only the start needed (the microdescriptors parsed
/// ahead and not taken, an unused consensus parse, a preload nobody took).
/// Returns the Tor heap freed in bytes. Called at ready; may be called again.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_release_start_memory() -> u32 {
    // #167: after a stop there is nothing to release (the stop freed it).
    let Some(_call) = crate::stopped::call() else { return 0 };
    release_start_memory()
}
fn release_start_memory() -> u32 {
    let before = crate::alloc::heap().current;
    arti_client::lab_observe::dir_pre::release_all();
    let preload = arti_client::lab_observe::dir_snapshot::take_preload_unused();
    let after = crate::alloc::heap().current;
    let freed = before.saturating_sub(after);
    svc().sink.emit(json!({"event":"start_memory_released","freed":freed,"heap_after":after,"preload_dropped":preload}));
    freed as u32
}

/// #105: cancel the start (simplego_tor_start.h): the load at boot stops at
/// its next check, the session stops (streams end, the client is
/// dropped), and what the start held is freed. Waits at most `timeout_ms`;
/// 0 or SG_STREAM_TIMEOUT as `sgtor_service_stop`.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_start_cancel(timeout_ms: u32) -> i32 {
    let end = Instant::now() + Duration::from_millis(u64::from(timeout_ms));
    let _call = crate::stopped::call_always();
    dirflash::STOP_LOAD.store(true, Relaxed);
    let rc = sgtor_service_stop(timeout_ms);
    if !end_preload(end) && rc == 0 { t::TIMEOUT } else { rc }
}

/// #103: the start crossed its ceiling: say so, free what the start holds, stop.
fn ceiling_stop(sink: &Arc<dyn client::Sink>, at: &str) -> anyhow::Error {
    // #107: the start's load threads end first (else they allocate into the
    // memory just given back: t107f8 aborted 4 s after its BLOCKED).
    dirflash::stop_load_and_wait();
    let (ceil, hit) = crate::alloc::ceiling();
    st::update(|x| x.arti_blocked = st::BLOCKED_MEMORY);
    // #112: or a block of 1 MiB or more did not fit the largest free block.
    let (n, size, largest, step) = crate::alloc::short();
    sink.emit(json!({"event":"start_ceiling_exceeded","at":at,"ceiling":ceil,"heap_seen":hit,"heap_now":crate::alloc::heap().current,
        "refused":n,"refused_size":size,"refused_largest_free":largest,"refused_step":step,"biggest_request":crate::alloc::biggest(),
        "arena_refused":crate::alloc::normal().3,
        // #153: refusals while the region had room in total (each one a failed, retried request);
        // whether a cold consensus went to the card (#122) or was decoded in RAM.
        "transient":crate::alloc::transient_since_start(),"card":CARD_THIS_START.load(Relaxed),
        "card_open_failed":CARD_OPEN_FAILED.load(Relaxed),
        "body_to_card":arti_client::lab_observe::dir::dirclient_card::body_dir_set()}));
    let why = if hit != 0 { "the start exceeded its memory ceiling" } else { "the start needs a larger free memory block" };
    t::set_status(t::STATE_FAILED, 0, why);
    release_start_memory();
    anyhow::anyhow!(why)
}

/// #097: the stored directory's load, started at boot (`sgtor_service_preload`).
type DirLoad = (dirflash::Loaded, Arc<dirflash::Dir>);
static PRELOAD: Mutex<Option<std::thread::JoinHandle<DirLoad>>> = Mutex::new(None);
/// #097: the preload dropped the stored directory (the lab cold start).
static PRELOAD_DISCARDED: AtomicBool = AtomicBool::new(false);
/// #097: the hardware backend's boot row, emitted when the session starts.
static HW_ROW: Mutex<Option<Value>> = Mutex::new(None);

/// #097: at boot, before the network: the crypto engines are checked and
/// turned on, and the stored directory is loaded and parsed ahead on other
/// threads (`dirflash`), while the device brings up its network and its core.
/// Call `sgtor_service_ignore_dir` first if the start shall ignore it.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_preload() -> i32 {
    use arti_client::lab_observe::dir_snapshot;
    let _call = crate::stopped::call_always();
    if !clear_stop() { return -1; }
    let mut slot = lock(&PRELOAD);
    if slot.is_some() { return 0; }
    board::register_cpu_clock();
    // #112: the start begins with this load (refusals before it do not count).
    crate::alloc::start_mark();
    let ignore = IGNORE_DIR.load(Relaxed);
    dirflash::PARSE_AHEAD.store(!ignore, Relaxed);
    dirflash::early_reset();
    arti_client::lab_observe::dir_pre::set_thread_hook(|| unsafe { board::tor_task_priority(1) });
    // #109: the thread deflating the store's texts runs at the main task's
    // priority too, so that it keeps up with the downloads.
    arti_client::lab_observe::dir_pack::set_thread_hook(|| unsafe { board::tor_task_priority(1) });
    dir_snapshot::preload_begin();
    // #112: its own name, the Kconfig priority and core (FreeRTOS).
    board::thread_next(c"tor-dirpre", stack_dirpre());
    let spawned = std::thread::Builder::new().name("dirpre".into()).stack_size(stack_dirpre()).spawn(move || {
        let _live = crate::stopped::live();
        /// Ends the preload for every waiter, even after a panic.
        struct End;
        impl Drop for End { fn drop(&mut self) { arti_client::lab_observe::dir_snapshot::preload_end(); } }
        let _end = End;
        // #098: the main task's priority (1), shared fairly with the device's
        // own start-up; the consensus is needed first. The microdescriptors'
        // thread runs at idle priority (dirflash).
        unsafe { board::tor_task_priority(1) };
        step("hw_start");
        *lock(&HW_ROW) = Some(super::hw::boot());
        step("preload_start");
        let r = dirflash::load(slots());
        if ignore { PRELOAD_DISCARDED.store(dir_snapshot::take_preload_unused(), Relaxed); }
        step("preload_end");
        r
    });
    match spawned {
        Ok(h) => { *slot = Some(h); 0 }
        Err(_) => { dir_snapshot::preload_end(); -1 }
    }
}

/// #109 lab: deflate the store's texts in RAM (level 1 to 9) or not (0) from
/// now on. On by default, level 1.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_pack(level: u8) {
    use arti_client::lab_observe::dir_pack;
    dir_pack::set_on(level != 0);
    if level != 0 { dir_pack::set_level(level); }
}

/// #100 lab: the next warm-start clock probe counts the first stored Guard as
/// failed without contacting it (exercises the fallback replacement).
static PROBE_FAIL_FIRST: AtomicBool = AtomicBool::new(false);
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_probe_fail_first() { PROBE_FAIL_FIRST.store(true, Relaxed); }

/// #100 lab: for one start, Arti's floor (only Arti's, not the device's check)
/// is the accepted clock's time, so every downloaded consensus counts as stale
/// there: the refusals, Arti's retries and the bound run on the board.
static STALE_TEST: AtomicBool = AtomicBool::new(false);
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_stale_test() { STALE_TEST.store(true, Relaxed); }

/// #119 lab: what a card writer without the key can do: one byte of a row in the
/// newest slot's compact file flipped, its block digest, the payload digest and the
/// header CRC recomputed, the MAC left as it was, in every compact file of the card
/// store (by path: the stopped session may still hold the slot files open). Returns
/// the offset of the last file altered (or -1; each refusal is printed).
/// The next start must refuse the file (`compact: mac`) and use the stored texts.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_compact_tamper() -> i64 {
    let mut last = -1;
    for slot in 0..2 {
        let path = std::path::Path::new(SD_FOLDER).join(format!("compact{slot}.bin"));
        match dirflash::lab_tamper_compact_file(&path, None) {
            Ok(off) => { println!("SG119 {{\"event\":\"compact_tamper_file\",\"slot\":{slot},\"offset\":{off}}}"); last = i64::from(off); }
            Err(e) => println!("SG119 {{\"event\":\"compact_tamper_file\",\"slot\":{slot},\"error\":{:?}}}", e),
        }
    }
    last
}

/// #122 lab: card I/O before and after, on this card, in the store's folder:
/// 3,600 KiB of directory-like text written through #121's writer (16 KiB
/// `BufWriter`, then a sync) and through #122's (`CardWriter`: one aligned
/// 64 KiB buffer, whole buffers, one sync), read back through #121's reader
/// (8 KiB `BufReader`) and #122's (`CardReader`, aligned 64 KiB), then 400
/// window read-backs (4 KiB at spread offsets, seek and read). The test files
/// are removed. One `SG122` row with the times (ms) and the card counters.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_card_bench() {
    use arti_client::lab_observe::dir::dirclient_card as card;
    use std::io::{Read, Seek, SeekFrom, Write};
    const TOTAL: usize = 3600 * 1024;
    let dir = std::path::Path::new(SD_FOLDER);
    let line = |i: usize, out: &mut Vec<u8>| {
        out.clear();
        let _ = write!(out, "r relay{i} {:016x}AAAAAAAAAAAA 2026-12-16 10:{:02}:00 198.51.100.{} 9001 0\nm {:032x}\ns Fast Guard Running Stable V2Dir Valid\nv Tor 0.4.8.{}\nw Bandwidth={}\n",
            (i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15), i % 60, i % 250, (i as u128).wrapping_mul(0x2545_f491_4f6c_dd1d), i % 20, i * 37 % 100_000);
    };
    let fill = |w: &mut dyn Write| -> std::io::Result<()> {
        let (mut n, mut i, mut l) = (0usize, 0usize, Vec::with_capacity(256));
        while n < TOTAL {
            line(i, &mut l);
            let k = l.len().min(TOTAL - n);
            w.write_all(&l[..k])?;
            n += k;
            i += 1;
        }
        Ok(())
    };
    let ms = |t: std::time::Instant| t.elapsed().as_millis() as u64;
    let arr = |c: card::Counters| [c.write_us, c.write_kb, c.writes, c.read_us, c.read_kb, c.reads, c.sync_us, c.open_us];
    let mut row = json!({"event":"card_bench","bytes":TOTAL});
    let old_p = dir.join("bench0.tmp");
    let new_p = dir.join("bench1.tmp");
    let r: Result<(), String> = (|| {
        // #121's writer (its counters are not the card module's: timed here).
        let t = std::time::Instant::now();
        let f = std::fs::File::create(&old_p).map_err(|e| e.to_string())?;
        let mut w = std::io::BufWriter::with_capacity(16 * 1024, f);
        fill(&mut w).map_err(|e| e.to_string())?;
        let f = w.into_inner().map_err(|e| e.to_string())?;
        let t_sync = std::time::Instant::now();
        f.sync_all().map_err(|e| e.to_string())?;
        drop(f);
        row["old_write_ms"] = json!(ms(t));
        row["old_sync_ms"] = json!(ms(t_sync));
        // #122's writer.
        let c0 = card::Counters::now();
        let t = std::time::Instant::now();
        let f = std::fs::File::create(&new_p).map_err(|e| e.to_string())?;
        let mut w = card::CardWriter::new(f, true).map_err(|e| e.to_string())?;
        fill(&mut w).map_err(|e| e.to_string())?;
        w.finish().map_err(|e| e.to_string())?;
        row["new_write_ms"] = json!(ms(t));
        row["new_write_card"] = json!(arr(card::Counters::now().since(&c0)));
        // #121's reader: 8 KiB BufReader, read in 8 KiB pieces.
        let t = std::time::Instant::now();
        let mut rd = std::io::BufReader::with_capacity(8 * 1024, std::fs::File::open(&old_p).map_err(|e| e.to_string())?);
        let mut buf = vec![0u8; 8 * 1024];
        let mut n = 0usize;
        loop { let k = rd.read(&mut buf).map_err(|e| e.to_string())?; if k == 0 { break } n += k; }
        row["old_read_ms"] = json!(ms(t));
        row["old_read_bytes"] = json!(n);
        // #122's reader.
        let c0 = card::Counters::now();
        let t = std::time::Instant::now();
        let mut rd = card::CardReader::open(&new_p).map_err(|e| e.to_string())?;
        let mut n = 0usize;
        loop { let k = rd.read(&mut buf).map_err(|e| e.to_string())?; if k == 0 { break } n += k; }
        row["new_read_ms"] = json!(ms(t));
        row["new_read_bytes"] = json!(n);
        row["new_read_card"] = json!(arr(card::Counters::now().since(&c0)));
        drop(rd);
        // Window read-backs: 4 KiB at spread offsets.
        let mut f = std::fs::File::open(&new_p).map_err(|e| e.to_string())?;
        let mut b4 = vec![0u8; 4096];
        let t = std::time::Instant::now();
        for i in 0..400usize {
            let at = (i.wrapping_mul(7919) % (TOTAL / 4096 - 1)) * 4096;
            f.seek(SeekFrom::Start(at as u64)).map_err(|e| e.to_string())?;
            f.read_exact(&mut b4).map_err(|e| e.to_string())?;
        }
        row["readback_400_ms"] = json!(ms(t));
        Ok(())
    })();
    let _ = std::fs::remove_file(&old_p);
    let _ = std::fs::remove_file(&new_p);
    if let Err(e) = r { row["error"] = json!(e); }
    println!("SG122 {row}");
}

/// #114 follow-up (lab): the next `n` directory snapshots fail as out of memory
/// (the save is deferred to a later check). Not in the production archive.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_save_fail(n: u32) { arti_client::lab_observe::dir_snapshot::lab_fail_snapshots(n); }

/// #115: the priority of the runtime's workers (0) and of the streamed LZMA
/// decoder (1): the Kconfig values (sg_tor_threads.c); 0 is the idle priority.
/// Before 0.115.0 both ran at the idle priority, whatever the Tor priority.
unsafe extern "C" {
    fn sgtor_runtime_priority() -> u32;
    fn sgtor_decode_priority() -> u32;
}
#[cfg(feature = "lab")]
static LAB_PRIO: [std::sync::atomic::AtomicU32; 2] =
    [std::sync::atomic::AtomicU32::new(u32::MAX), std::sync::atomic::AtomicU32::new(u32::MAX)];
fn set_priority(kind: usize) {
    #[cfg(feature = "lab")]
    let lab = LAB_PRIO[kind].load(Relaxed);
    #[cfg(not(feature = "lab"))]
    let lab = u32::MAX;
    let p = if lab != u32::MAX { lab } else if kind == 0 { unsafe { sgtor_runtime_priority() } } else { unsafe { sgtor_decode_priority() } };
    if p == 0 { unsafe { board::tor_lower_priority() } } else { unsafe { board::tor_task_priority(p) } }
}
/// #115 (lab): the runtime's and the decoder's priority for the next start
/// (u32::MAX: the Kconfig value; 0: idle, as before 0.115.0), stock Arti's fixed
/// 60 s body timeout (1) or the progress rule (0), and the download timeline.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_prio(rt: u32, dec: u32, fixed_timeout: u32) {
    LAB_PRIO[0].store(rt, Relaxed);
    LAB_PRIO[1].store(dec, Relaxed);
    arti_client::lab_observe::dir::dirclient::set_fixed_timeout(fixed_timeout == 1);
    arti_client::lab_observe::dir::dirclient::trace::ENABLED.store(true, Relaxed);
}

/// #098 lab: the home relay the core will open first (host, port, its keyHash
/// as the isolation's relay id), set by the device after the core loaded.
static WARMUP: Mutex<Option<(String, u16, [u8; 32])>> = Mutex::new(None);

/// #098 lab: the onion connection to the home relay is started by the Tor side
/// as soon as streams can open: one stream with exactly the isolation the core
/// uses for it (relay id = keyHash, purpose MAIN, no slot), closed at once. Arti
/// keeps that rendezvous circuit for this isolation (10 min after last use), so
/// the core's own open finds it built or being built. Nothing is checked
/// differently; no host is logged.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sgtor_lab_set_warmup(host: *const std::ffi::c_char, port: u16, relay_id: *const u8) {
    if host.is_null() || relay_id.is_null() { return; }
    let Ok(h) = (unsafe { std::ffi::CStr::from_ptr(host) }).to_str() else { return };
    let mut id = [0u8; 32];
    // SAFETY: the caller passes 32 bytes.
    id.copy_from_slice(unsafe { std::slice::from_raw_parts(relay_id, 32) });
    *lock(&WARMUP) = Some((h.to_string(), port, id));
}

fn warmup(sink: Arc<dyn client::Sink>) {
    let Some((host, port, relay_id)) = lock(&WARMUP).clone() else { return };
    let iso = t::Isolation { relay_id, purpose: 0, peer_slot: -1, slot_generation: 0 };
    step("warmup_start");
    let mut tries = Vec::new();
    for attempt in 1..=2 {
        let t0 = Instant::now();
        let rc = match t::open(&host, port, &iso, 60_000) {
            Ok(s) => { t::close(s); 0 }
            Err(e) => e,
        };
        tries.push(json!({"attempt":attempt,"rc":rc,"ms":t0.elapsed().as_millis() as u64,"end":boot_ms()}));
        if rc == 0 { break; }
    }
    step("warmup_end");
    sink.emit(json!({"event":"warmup","tries":tries}));
}

/// #096: how often the status refresher reads the directory's relay count.
const RELAYS_EVERY: Duration = Duration::from_secs(30);

/// #092: keeps a compact copy of the start rows, so a capture that missed the
/// first seconds (COM8 re-enumerates on a reset) still gets them again with
/// `start_summary`, 120 s after ready.
struct Keep { inner: Arc<dyn client::Sink>, kept: Mutex<Vec<Value>> }
impl client::Sink for Keep {
    fn emit(&self, row: Value) {
        let e = row.get("event").and_then(|e| e.as_str()).unwrap_or("");
        if matches!(e, "tor_start" | "guards_loaded" | "clock_start" | "clock_probe" | "clock_set" | "clock_not_set"
                       | "bootstrapped_tor" | "clock_ready" | "tor_ready" | "dir_loaded") {
            let mut r = row.clone();
            if let Some(o) = r.as_object_mut() {
                for k in ["res", "observe", "loaded", "hash"] { o.remove(k); }
                if let Some(c) = o.get_mut("clock").and_then(|c| c.as_object_mut()) { c.remove("obs"); }
                if let Some(Value::Array(rs)) = o.get_mut("results") {
                    for x in rs.iter_mut() { if let Some(xo) = x.as_object_mut() { xo.retain(|k, _| matches!(k.as_str(), "kind" | "ok" | "used" | "delay_ms" | "error")); } }
                }
            }
            lock(&self.kept).push(r);
        }
        self.inner.emit(row);
    }
    fn resources(&self) -> Value { self.inner.resources() }
}

/// The status a running client shows: no IP beats everything else.
fn starting(pct: u8, phase: &str) {
    if svc().link.is_up() {
        t::set_status(t::STATE_STARTING, pct, &format!("bootstrapping: {phase}"));
    } else {
        t::set_status(t::STATE_WAITING_NETWORK, 0, "waiting for the network");
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_init() {
    let s = svc();
    t::set_status(t::STATE_OFF, 0, "Tor off");
    let sink = s.sink.clone();
    t::set_logger(Box::new(move |row| sink.emit(row)));
    t::set_clock(|| boot_ms().max(0) as u64);
    unsafe { sgtor_set_stopped_probe(sgtor_service_stopped); sgtor_set_wipe_hold(wipe_hold) };
}

/// #167: true: the wipe begins (false: a device call is in flight, no wipe);
/// false: it has ended.
extern "C" fn wipe_hold(on: bool) -> bool {
    if on { crate::stopped::wipe_begin() } else { crate::stopped::wipe_end(); true }
}

/// #167: how long a start waits for a stopped run's last work.
const OLD_RUN: Duration = Duration::from_secs(2);
/// #167: before a start clears the stop: everything the stop shall end has
/// ended, else the old run would lose its stop and go on (its session, a load,
/// a parse on a blocking thread). False: something of it still runs.
fn old_run_ended() -> bool {
    if !crate::stopped::is_stopped() { return true; }
    let end = Instant::now() + OLD_RUN;
    loop {
        let session = lock(&svc().running).as_ref().is_some_and(|r| !r.thread.is_finished());
        let (bits, _, _) = crate::stopped::state();
        if !session && bits & (crate::stopped::RUN_SESSION | crate::stopped::RUN_THREADS | crate::stopped::RUN_WORK) == 0 { return true; }
        if Instant::now() >= end { return false; }
        std::thread::sleep(Duration::from_millis(10));
    }
}

/// #167: end the load at boot (`STOP_LOAD` is set) and free what it holds;
/// false if its thread still runs at `end` (its handle is kept).
fn end_preload(end: Instant) -> bool {
    // #107: the thread parsing ahead is waited for, so nothing allocates after
    // the release below.
    dirflash::stop_load_and_wait();
    let pending = lock(&PRELOAD).take();
    if let Some(h) = pending {
        while !h.is_finished() && Instant::now() < end { std::thread::sleep(Duration::from_millis(10)); }
        if h.is_finished() { let _ = h.join(); } else { *lock(&PRELOAD) = Some(h); }
    }
    arti_client::lab_observe::dir_pre::release_all();
    let _ = arti_client::lab_observe::dir_snapshot::take_preload_unused();
    lock(&PRELOAD).is_none()
}

/// #167: a new start's side of the stop: the old run has ended, a load that a
/// stop cancelled is dropped (its directory was not loaded), and only then are
/// the stop's flags cleared, all of them. False: the old run still ends.
fn clear_stop() -> bool {
    if !crate::stopped::is_stopped() && !dirflash::STOP_LOAD.load(Relaxed) { return true; }
    if dirflash::STOP_LOAD.load(Relaxed) && !end_preload(Instant::now() + OLD_RUN) { return false; }
    if !old_run_ended() { return false; }
    // #153: a stop's cancellation ends with it.
    arti_client::lab_observe::prof::cancel::set(false);
    dirflash::STOP_LOAD.store(false, Relaxed);
    STOPPING.store(false, Relaxed);
    crate::stopped::set_stopped(false);
    // The link state told since the stop.
    crate::stopped::link_at_start(|up| { svc().link.set(up); });
    true
}

fn start(provision: bool) -> i32 {
    let s = svc();
    let _call = crate::stopped::call_always();
    // #167: a run that is being stopped is no running one (a start then
    // returned 0 and nothing started).
    if !clear_stop() { return -1; }
    let mut r = lock(&s.running);
    if let Some(run) = r.as_ref() {
        if !run.thread.is_finished() { return 0; }
        r.take();
    }
    let stop = Arc::new(AtomicBool::new(false));
    let stop2 = stop.clone();
    let stop3 = stop.clone();
    // #153: the start's own work begins (a refresh waits for it, see the
    // snapshot thread). The stop's flags were cleared above (`clear_stop`).
    arti_client::lab_observe::dir::START_WORK.store(true, Relaxed);
    // #175: and its first connection goes before a refresh that can wait.
    arti_client::lab_observe::dir::first::begin();
    st::begin(arti_client::lab_observe::circ::BUILT.load(Relaxed));
    t::set_status(t::STATE_WAITING_TIME, 0, "establishing the clock over Tor");
    // #112: its own name, the Kconfig priority and core (FreeRTOS).
    board::thread_next(c"tor-main", stack_main());
    // #145 LAB: the region's allocator learns each thread's activity.
    arti_client::lab_observe::prof::activity::set_hook(|a| unsafe { sgtor_label_set(a) });
    // #156: the session runs from here until its thread's last act.
    crate::stopped::set_session(true);
    let thread = std::thread::Builder::new().name("tor".into()).stack_size(stack_main()).spawn(move || {
        let _live = crate::stopped::live();
        arti_client::lab_observe::prof::activity::set(arti_client::lab_observe::prof::activity::START);
        let sink = svc().sink.clone();
        let rc = match session(stop2, provision) {
            Ok(()) => { st::set_svc(st::SVC_OFF); t::set_status(t::STATE_OFF, 0, "Tor off"); 0 }
            // #167: work that a stop ended is no failure of Tor.
            Err(_) if stop3.load(Relaxed) => {
                sink.emit(json!({"event":"start_stopped","at":"session","ms":boot_ms()}));
                t::uninstall();
                st::set_svc(st::SVC_OFF);
                t::set_status(t::STATE_OFF, 0, "Tor off");
                0
            }
            Err(e) => {
                st::set_svc(st::SVC_FAILED);
                let text = format!("{e:#}");
                sink.emit(json!({"event":"tor_failed","error":text,"res":sink.resources()}));
                t::uninstall();
                t::set_status(t::STATE_FAILED, 0, &text);
                1
            }
        };
        // #131: the session's data leaves the region's live blocks: the compact
        // store's key (loaded again at the next start, warm::load_compact_key) and
        // the transport's isolation groups. Freed, the wipe reaches them.
        dirflash::set_mac_key(None);
        t::forget_session();
        // #150: the channel log's records of this session (relay identities and
        // a Weak per channel, which keeps the channel's allocation) were kept
        // across the stop: about 19 region blocks a cycle in #147's L series.
        let chan_log = arti_client::lab_observe::chan::end_session();
        stop_step(9);
        sink.emit(json!({"event":"tor_thread_end","rc":rc,"chan_log":chan_log,"res":sink.resources()}));
        crate::stopped::set_session(false);
    });
    match thread {
        Ok(thread) => { *r = Some(Running { stop, thread }); 0 }
        Err(_) => { crate::stopped::set_session(false); st::set_svc(st::SVC_FAILED); t::set_status(t::STATE_FAILED, 0, "cannot start the Tor thread"); -1 }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_start() -> i32 { start(false) }

/// #092 lab: an explicit cold start (empty Guard state provisioned, as the #090
/// run record's provisioning bit did). Stops a running session first.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_start_cold() -> i32 {
    let _ = sgtor_service_stop(5000);
    start(true)
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_stop(timeout_ms: u32) -> i32 {
    let s = svc();
    let _call = crate::stopped::call_always();
    let run = lock(&s.running).take();
    let Some(run) = run else {
        crate::stopped::set_stopped(true);
        // #167: a load at boot without a session ends too (it ran on, unseen).
        if lock(&PRELOAD).is_none() { return 0; }
        dirflash::STOP_LOAD.store(true, Relaxed);
        return if end_preload(Instant::now() + Duration::from_millis(u64::from(timeout_ms))) { 0 } else { t::TIMEOUT };
    };
    let t0 = Instant::now();
    // #167: from here to the next start a link change is only noted, an open is
    // refused: nothing the device does then uses Tor's heap.
    crate::stopped::set_stopped(true);
    dirflash::STOP_LOAD.store(true, Relaxed);
    #[cfg(feature = "lab")]
    {
        *lock(&STOP_AT) = Some(t0);
        for a in &STOP_STEPS { a.store(u32::MAX, Relaxed); }
        lock(&RAISED_PRIO).clear();
    }
    STOPPING.store(true, Relaxed);
    #[cfg(feature = "lab")]
    WRITES_AT_STOP.store(tor_persist::LAB_WRITES.load(Relaxed), Relaxed);
    run.stop.store(true, Relaxed);
    // #158: a save (or a load) lowered to the idle priority is raised now, so
    // that it reaches its next chunk although a load holds the CPU.
    let raised = raise_lowered();
    // #153: the directory work (a refresh's diff, a streamed parse, card files,
    // a save) ends at its next batch boundary instead of running to its end.
    let cancel = || arti_client::lab_observe::prof::cancel::active();
    arti_client::lab_observe::prof::cancel::set(true);
    arti_client::lab_observe::dir::START_WORK.store(false, Relaxed);
    let refresh_held = arti_client::lab_observe::dir::first::holding();
    arti_client::lab_observe::dir::first::end();
    if refresh_held { svc().sink.emit(json!({"event":"refresh_hold","end":"stopped","ms":boot_ms()})); }
    let active_at_stop = cancel();
    // #169: the session and the save thread see it now, not at their next look.
    crate::stopped::wake();
    // Streams end now, not when the thread gets to it.
    t::uninstall();
    let end = Instant::now() + Duration::from_millis(u64::from(timeout_ms));
    while !run.thread.is_finished() && Instant::now() < end { std::thread::sleep(Duration::from_millis(20)); }
    if run.thread.is_finished() {
        let _ = run.thread.join();
        // #153: and the long loops still running on other threads (blocking work
        // the runtime's shutdown did not wait for) have ended.
        while cancel() != 0 && Instant::now() < end { std::thread::sleep(Duration::from_millis(10)); }
        let left = cancel();
        #[cfg_attr(not(feature = "lab"), allow(unused_mut))]
        let mut row = json!({"event":"tor_stop","ms":t0.elapsed().as_millis() as u64,"active_at_stop":active_at_stop,
            "active_left":left,"cancelled":arti_client::lab_observe::prof::cancel::seen_count(),"raised":raised});
        #[cfg(feature = "lab")]
        {
            row["raised_prio"] = json!(lock(&RAISED_PRIO).clone());
            row["save_gaps"] = save_gaps();
            row["steps"] = stop_steps();
            // #169: [work, ms it had run at the stop, ms from the stop to its end].
            row["ran_at_stop"] = json!(arti_client::lab_observe::prof::stoptrace::rows());
        }
        s.sink.emit(row);
        st::set_svc(st::SVC_OFF);
        t::set_status(t::STATE_OFF, 0, "Tor off");
        if left != 0 { t::TIMEOUT } else { 0 }
    } else {
        // Keep the handle: a later start waits for this one to finish.
        *lock(&s.running) = Some(run);
        t::TIMEOUT
    }
}

/// #156: what of Tor still runs (Rust's view): bits [`crate::stopped`]
/// (1 the session's thread, 2 Tor threads, 4 directory work); `out` (room for
/// `n` values): [Tor threads alive, directory loops running, the session's
/// handle kept after a stop that timed out (1/0)]. 0: nothing runs.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_stopped(out: *mut u32, n: usize) -> u32 {
    let (mut bits, threads, work) = crate::stopped::state();
    let kept = lock(&svc().running).as_ref().is_some_and(|r| !r.thread.is_finished());
    if kept { bits |= crate::stopped::RUN_SESSION; }
    if !out.is_null() {
        let v = [threads as u32, work as u32, kept as u32];
        // SAFETY: the caller gives room for n values.
        for (i, x) in v.iter().enumerate().take(n) { unsafe { *out.add(i) = *x }; }
    }
    bits
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_link(up: bool) {
    // #167: after a stop only noted (outside Tor's heap); the next start takes it.
    let Some(_call) = crate::stopped::link_changed(up) else { return };
    let s = svc();
    if s.link.set(up) {
        s.sink.emit(json!({"event":"link","up":up,"res":s.sink.resources()}));
        let st = t::status();
        if !up && (st.state == t::STATE_READY || st.state == t::STATE_STARTING) {
            t::set_status(t::STATE_WAITING_NETWORK, 0, "waiting for the network");
        } else if up && st.state == t::STATE_WAITING_NETWORK {
            let ready = lock(&s.client).as_ref().is_some_and(|c| c.bootstrap_status().ready_for_traffic());
            if ready { t::set_status(t::STATE_READY, 100, "ready") } else { starting(0, "connecting") }
        }
    }
}

/// D4: how many of the addresses Tor connected to are relays of the current
/// consensus or fallback directories. Counts only; no address is printed.
/// #092: also the board-wide lwIP counters (connects, DNS, UDP besides DHCP).
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_check_targets() {
    let _call = crate::stopped::call_always();
    let s = svc();
    let targets: Vec<std::net::SocketAddr> = lock(&s.wire.targets).iter().copied().collect();
    let client = lock(&s.client).clone();
    let (mut in_consensus, mut in_fallbacks, mut neither) = (0usize, 0usize, 0usize);
    use tor_linkspec::HasAddrs;
    let netdir = client.as_ref().and_then(|c| c.lab_netdir());
    // The fallback directories of the client's own configuration (Arti's defaults).
    let fb: std::collections::HashSet<std::net::SocketAddr> = client::config(std::path::Path::new("/tor"), None).ok()
        .and_then(|c| c.dir_mgr_config().ok())
        .map(|d| d.fallbacks().iter().flat_map(|f| f.addrs().collect::<Vec<_>>()).collect()).unwrap_or_default();
    let relays: std::collections::HashSet<std::net::SocketAddr> = netdir.as_ref()
        .map(|nd| nd.relays().flat_map(|r| r.addrs().collect::<Vec<_>>()).collect()).unwrap_or_default();
    for a in &targets {
        if relays.contains(a) { in_consensus += 1 } else if fb.contains(a) { in_fallbacks += 1 } else { neither += 1 }
    }
    s.sink.emit(json!({"event":"d4_targets","distinct":targets.len(),"in_consensus":in_consensus,
        "in_fallbacks_only":in_fallbacks,"other":neither,"netdir":netdir.is_some(),
        "connects":s.wire.connects.load(Relaxed),"failed":s.wire.failed.load(Relaxed)}));
    if let Some(c) = client { s.sink.emit(board::d4_row(&c)); }
}

/// Tor's own heap (every Rust allocation of the archive, counted by the
/// global allocator): current, peak since boot, peak of the current phase.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_heap(out: *mut u64, n: usize) -> usize {
    if out.is_null() || n < 3 { return 0; }
    let h = crate::alloc::heap();
    // SAFETY: the caller passes room for n >= 3 values.
    unsafe {
        *out = h.current as u64;
        *out.add(1) = h.peak as u64;
        *out.add(2) = h.phase_peak as u64;
    }
    3
}

/// Memory and transport counters, on demand (console) and every 60 s.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_report(tag: u32) {
    // #167: a lab console asks for it after a stop too (never beside a wipe).
    #[cfg(feature = "lab")]
    let _call = crate::stopped::call_always();
    #[cfg(not(feature = "lab"))]
    let Some(_call) = crate::stopped::call() else { return };
    let s = svc();
    let st = t::status();
    s.sink.emit(json!({"event":"tor_res","tag":tag,"state":st.state,"progress":st.progress,
        "transport":t::counters_json(),"observe":warm::observe(),"res":s.sink.resources()}));
}

/// #092: the clock now (console "clock"; the runner stamps its reference on arrival).
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_clock_row() {
    let _call = crate::stopped::call_always();
    let s = svc();
    let c = lock(&s.clock).clone();
    let row = match c { Some(c) => timesync::row(&c, "asked"), None => json!({"event":"clock","tag":"asked","clock":Value::Null}) };
    s.sink.emit(row);
}

/// #092 lab: re-estimate the clock at the next tick (console "reest").
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_reestimate_now() { REEST_NOW.store(true, Relaxed); }

/// #094 lab: the exit path's budget and switch (console "exitpath", "exitpath
/// on", "exitpath off"): 0 status, 1 on, 2 off; emits an `exit_path` row.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_exit_path(cmd: i32) { super::arti::exit_path_cmd(cmd); }

/// #096 lab: the next start ignores the stored directory (true) or uses it.
/// The flash keeps it either way.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_ignore_dir(on: bool) { IGNORE_DIR.store(on, Relaxed); }

/// #105: new circuits (sgtor_new_circuits in sg_tor_status.c, which calls
/// this): no current circuit is given out again, onion service connections are
/// forgotten, every stream ends (CLOSED) so its owner reconnects on a new
/// circuit. The Guards stay. 0, or -1 if Tor is not running.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_new_circuits() -> i32 {
    let Some(_call) = crate::stopped::call() else { return -1 }; // #167
    let s = svc();
    let _held = t::hold_client(); // #171: dropped after `c`
    let Some(c) = lock(&s.client).clone() else { return -1 };
    if !c.lab_new_circuits() { return -1; }
    t::cancel_opens();
    t::end_all(t::CLOSED);
    s.sink.emit(json!({"event":"new_circuits","ms":boot_ms()}));
    0
}

/// #096: whether Tor itself connected (or tried to connect) to this IPv4
/// address (network order) and port. For the device's leak counter: a TCP
/// connect of the IP stack to any other target was not made by Tor.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_is_tor_target(ip_be: u32, port: u16) -> bool {
    let a = std::net::SocketAddr::from((std::net::Ipv4Addr::from(u32::from_be(ip_be)), port));
    lock(&svc().wire.targets).contains(&a)
}

/// #096: the raw status for simplego_tor_status.h (`size` must be
/// `status::RAW_SIZE`). Cheap: two short locks and a few atomics.
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_status_raw(out: *mut st::Raw, size: usize) -> bool {
    if out.is_null() || size != st::RAW_SIZE { return false; }
    let mut r = st::get();
    // #167: the clock's record is the session's (in Tor's heap): not after a stop.
    let call = crate::stopped::call();
    if let Some(tc) = call.as_ref().and_then(|_| lock(&svc().clock).clone()) {
        let c = lock(&tc);
        let (g, f) = c.kinds();
        r.clock_heard = u16::try_from(g + f).unwrap_or(u16::MAX);
        if let Some(e) = c.accepted() {
            r.clock_agree = u16::try_from(e.agree).unwrap_or(u16::MAX);
            r.clock_spread_ms = i32::try_from(e.spread_ms).unwrap_or(i32::MAX);
        }
    }
    drop(call);
    let circ = &arti_client::lab_observe::circ::OPEN;
    r.circ_open = circ.load(Relaxed);
    // #133: kilobytes since boot (wrapping) for the estimate's consensus
    // progress (sg_tor_status.c). #137: the consensus response body's own
    // bytes (tor-dirclient), no longer all of Tor's channel bytes (the load's
    // streams counted too and ran the figure ahead of the download).
    r.pad2 = (arti_client::lab_observe::dir::dirclient::trace::consensus_body_rx() / 1024) as u32;
    r.circ_built = st::built_since(arti_client::lab_observe::circ::BUILT.load(Relaxed));
    r.onion_streams = u32::try_from(t::counters().live_onion.load(Relaxed)).unwrap_or(u32::MAX);
    r.exit = super::arti::exit_path_state();
    r.heap = crate::alloc::heap().current as u64;
    // SAFETY: the caller passes room for one Raw (size checked above).
    unsafe { out.write(r) };
    true
}

/// Set the platform clock, libc and the core to the trusted clock.
fn publish_clock(platform: &PlatformTime, tc: &Mutex<clock::TrustedClock>) -> anyhow::Result<i64> {
    let ms = lock(tc).now_ms(Instant::now());
    platform.update(ms, Source::TorVerified, false)?;
    unsafe { simplego_tor_clock_set(ms) };
    Ok(ms)
}

fn session(stop: Arc<AtomicBool>, provision: bool) -> anyhow::Result<()> {
    tokio::task::yield_now().await; // #178 CI FAULT: an await that does not see a stop
    let s = svc();
    let keep = Arc::new(Keep { inner: s.sink.clone(), kept: Mutex::new(Vec::new()) });
    let sink: Arc<dyn client::Sink> = keep.clone();
    let origin = Instant::now();
    let (mut rtc_ms, mut lab_ms) = (0i64, 0i64);
    unsafe { desk_start_readings(&mut rtc_ms, &mut lab_ms) };
    alloc::register_stage_probe();
    // #112: log lines through a writer that drops them when the console
    // fails (the Phone's USB console returns EIO without a host), and no
    // report of that on stderr (tracing-subscriber's own eprintln! panicked).
    let _ = tracing_subscriber::fmt().with_max_level(tracing::Level::INFO).with_ansi(false)
        .without_time().with_target(true).with_writer(|| crate::sgtor::lossy::Lossy::stdout())
        .log_internal_errors(false).try_init();
    // #092: no time from the PC or the core. The platform clock stays unset
    // (Arti's trusted wall clock reads as the epoch) until the rule accepts.
    let platform = Arc::new(PlatformTime::cold(false));
    let _ = futures_rustls::rustls::crypto::ring::default_provider().install_default();
    let t0 = Instant::now();
    // #097: the steps of the boot-time preload stay (one session per boot).
    // #141: an earlier session's steps of this boot go (#140 L ran 15 sessions
    // on one boot: STEPS grew by about 16 entries a start and was never cut).
    {
        let mut st = lock(&STEPS);
        if let Some(i) = st.iter().position(|(n, _)| *n == "session") { st.truncate(i); st.shrink_to_fit(); }
    }
    step("session");
    sink.emit(json!({"event":"tor_start","lab":cfg!(feature = "lab"),"provision":provision,"rtc":rtc_ms > 0,"lab_start":lab_ms > 0,
                     "res":sink.resources()}));
    board::stacks(10);

    // 1. Durable state (provisioned only on the explicit cold start), floor, directory.
    let state = warm::open_state(provision)?;
    step("state_open");
    let floor = warm::stored_floor(&state)?;
    let guards = warm::guard_fingerprint(&state)?;
    // #119: the compact files' MAC key, from the durable state (presence only in rows).
    let compact_key = warm::load_compact_key(&state);
    sink.emit(json!({"event":"guards_loaded","floor":floor,"present":guards.is_some(),
        "compact_key":compact_key.as_ref().is_ok_and(|k| *k),"compact_key_error":compact_key.err(),
        "sample":guards.as_ref().map(|g| g.0),"confirmed":guards.as_ref().map(|g| g.1),"hash":guards.as_ref().map(|g| g.2.clone())}));
    let tl = Instant::now();
    step("dir_load_start");
    if let Some(row) = lock(&HW_ROW).take() { sink.emit(row); }
    let ignore_dir = IGNORE_DIR.load(Relaxed);
    // #097: the load started at boot answers the floor as soon as its index is
    // checked; its end is joined after the clock. Without a preload, the load
    // runs here as before #097.
    let preloaded = lock(&PRELOAD).take();
    // #112: without a preload the start begins here.
    if preloaded.is_none() { crate::alloc::start_mark(); }
    // #167: a stop during the first reads of the stored directory (each ends
    // at its own next look).
    let stopped_at = |at: &str| {
        sink.emit(json!({"event":"start_stopped","at":at,"ms":boot_ms()}));
        Ok(())
    };
    let (early, dir_load) = match preloaded {
        Some(h) => match dirflash::early_wait(&stop) {
            Some(e) => (e, Err(h)),
            None => return stopped_at("dir_index"),
        },
        None => {
            board::thread_next(c"tor-dirload", 48 * 1024);
            let h = std::thread::Builder::new().name("dirload".into()).stack_size(48 * 1024)
                .spawn(|| { let _live = crate::stopped::live(); let _low = lower_here(); dirflash::load(slots()) })?;
            while !h.is_finished() && !stop.load(Relaxed) { std::thread::sleep(Duration::from_millis(20)); }
            if stop.load(Relaxed) { return stopped_at("dir_load"); }
            let r: DirLoad = h.join().map_err(|_| anyhow::anyhow!("directory load thread panicked"))?;
            // #096 lab: the stored directory stays in flash, Arti starts without it.
            if ignore_dir { PRELOAD_DISCARDED.store(arti_client::lab_observe::dir_snapshot::discard_preload(), Relaxed); }
            let e = dirflash::Early { slot: r.0.slot.is_some(), format: r.0.format, newest_va: r.0.newest_va };
            (e, Ok(r))
        }
    };
    step("dir_load_end");
    let dir_stored = early.slot && !ignore_dir;
    st::update(|r| r.dir_stored = u8::from(dir_stored));
    let legacy = dir_stored && early.format < 3;
    let snap_va = if early.slot { early.newest_va } else { 0 };
    let tc = Arc::new(Mutex::new(clock::TrustedClock::new(origin, floor.max(snap_va),
        (rtc_ms > 0).then_some(rtc_ms), (lab_ms > 0).then_some(lab_ms))));
    *lock(&s.clock) = Some(tc.clone());
    sink.emit(json!({"event":"clock_start","stored_floor":floor,"snapshot_va":snap_va,"build_floor":clock::BUILD_FLOOR_S,
        "floor_above_snapshot_s":floor.saturating_sub(snap_va),"clock":timesync::status(&tc)}));
    let policy = Arc::new(Mutex::new(warm::DirPolicy {
        interval: DIR_INTERVAL, last_va: snap_va, last_save: None, saves: 0, failures: 0, deferred_no_memory: 0 }));

    // #106: with a start ceiling, the start never ends in an abort where it can
    // see it coming: if the ceiling is crossed already (the load at boot) or
    // PSRAM cannot hold the runtime's thread stacks (PSRAM, not Tor's heap:
    // t106fw aborted here, "OS can't spawn worker thread"), BLOCKED (memory).
    if crate::alloc::ceiling().0 != 0 {
        let (free, _, largest, _) = board::psram();
        if crate::alloc::memory_stop() || free < RUNTIME_ROOM || largest < RUNTIME_STACK as i64 {
            sink.emit(json!({"event":"start_room","psram_free":free,"psram_largest":largest,"needed":RUNTIME_ROOM}));
            // #107: the load at boot may still run: stop it and wait for it, so
            // what it holds is released with the rest.
            dirflash::STOP_LOAD.store(true, Relaxed);
            if let Err(h) = dir_load { let _ = h.join(); }
            return Err(ceiling_stop(&sink, "runtime"));
        }
    }
    // #112: the runtime's workers (and the blocking threads they start) are "tor-rt".
    board::thread_next(c"tor-rt", RUNTIME_STACK);
    let tokio_rt = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2).max_blocking_threads(2).thread_stack_size(RUNTIME_STACK)
        .on_thread_stop(crate::stopped::thread_ended)
        .on_thread_start(|| {
            // #156: the runtime's workers and blocking threads are Tor threads.
            crate::stopped::thread_started();
            set_priority(0);
            // #145 LAB: the runtime's threads: channels, circuits and the
            // downloads' network work, unless a directory part sets its own.
            arti_client::lab_observe::prof::activity::set(arti_client::lab_observe::prof::activity::CIRCUIT);
        })
        .enable_time().build()?;
    let run_sink = sink.clone();
    let counters = s.wire.clone();
    let link = s.link.clone();
    let stop_task = stop.clone();
    let warm_start = guards.is_some() && !provision;
    // #169: what the stop stores first, and its result (`EarlyStore`).
    type EarlyStore<T> = Arc<Mutex<Option<T>>>;
    let early_client: EarlyStore<_> = Arc::default();
    let early_done: EarlyStore<Result<(), String>> = Arc::default();
    let (early_session, early_result) = (early_client.clone(), early_done.clone());
    // #170: who writes what changed after that, when the runtime has ended.
    let last_owner: EarlyStore<tor_persist::DurableStateMgr> = Arc::default();
    let last_session = last_owner.clone();
    let mut task = tokio_rt.spawn(async move {
        let sink = run_sink;
        let watch_sink = sink.clone();
        tokio::spawn(async move { board::watch_updates(watch_sink).await });
        // #169: threads of Tor that ended are freed here (their stacks), not by
        // FreeRTOS's idle task; also at every thread's start and end and by
        // simplego_tor_stopped().
        tokio::spawn(async { loop {
            tokio::time::sleep(Duration::from_millis(250)).await;
            // SAFETY: a call without arguments; it frees ended threads only.
            unsafe { sgtor_threads_reap(); }
        } });
        // #115 (lab): one row per consensus body: its timeline and where it waited.
        #[cfg(feature = "lab")]
        {
            let trace_sink = sink.clone();
            tokio::spawn(async move {
                use arti_client::lab_observe::dir::dirclient::trace;
                let mut last = 0usize;
                loop {
                    tokio::time::sleep(Duration::from_secs(1)).await;
                    let (sent, backlog) = trace::live();
                    if sent != last && sent > 0 {
                        trace_sink.emit(json!({"event":"dl_live","bytes":sent,"backlog":backlog}));
                        last = sent;
                    }
                    for t in trace::take() {
                        trace_sink.emit(json!({"event":"dl_trace","bucket_ms":trace::BUCKET_MS,"total":t.total,"ms":t.ms,
                            "outcome":t.outcome,"fixed":t.fixed,"read_wait_ms":t.read_wait_ms,"send_ms":t.send_ms,
                            "dec_wait_ms":t.dec_wait_ms,"backlog_max":t.backlog_max,"wire":t.wire,"backlog":t.backlog}));
                        last = 0;
                    }
                }
            });
        }
        // 2. The clock. The client exists, but nothing of Tor runs before the estimate.
        let floor_t = UNIX_EPOCH + Duration::from_secs(lock(&tc).floor_s());
        let rt = live::provisional_runtime(platform.clone(), floor_t, origin, SOCKET_SLOTS, counters.clone(), Some(link.clone()))?;
        let client = warm::build(rt, Some(MEMORY_MAX))?;
        step("client_built");
        let owner = client.lab_statemgr();
        *lock(&early_session) = Some((client.clone(), owner.clone()));
        *lock(&last_session) = Some(owner.clone());
        // #096: counts for the status, once a second (relays less often).
        {
            let (client, tc, stop) = (client.clone(), tc.clone(), stop_task.clone());
            let stored_va = if dir_stored { snap_va } else { 0 };
            tokio::spawn(async move {
                let mut relays_at: Option<(Instant, std::time::SystemTime)> = None;
                while !stop.load(Relaxed) {
                    let now = Instant::now();
                    let trusted = { let c = lock(&tc); c.accepted().map(|_| c.now_ms(now)) };
                    let life = client.lab_consensus_lifetime();
                    let va_s = life.and_then(|(va, _)| va.duration_since(UNIX_EPOCH).ok()).map(|d| d.as_secs())
                        .or((stored_va > 0).then_some(stored_va));
                    let age = match (trusted, va_s) { (Some(ms), Some(va)) => ms.div_euclid(1000) - va as i64, _ => st::UNKNOWN_AGE };
                    let guards = client.lab_usable_guards().map_or(st::UNKNOWN_U32, |n| n as u32);
                    let primary = client.lab_primary_guards().map_or(st::UNKNOWN_U32, |n| n as u32);
                    let vanguards = client.lab_vanguard_mode().unwrap_or(st::UNKNOWN_U8);
                    let va_now = life.map(|(va, _)| va);
                    let recount = match (relays_at, va_now) {
                        (_, None) => false,
                        (None, Some(_)) => true,
                        (Some((at, va)), Some(v)) => v != va || now.duration_since(at) >= RELAYS_EVERY,
                    };
                    let relays = if recount {
                        relays_at = va_now.map(|v| (now, v));
                        // #170: a stop ends the count.
                        Some(client.lab_netdir().map_or(0, |nd| nd.relays().take_while(|_| !stop.load(Relaxed)).count() as u32))
                    } else { None };
                    st::update(|r| {
                        r.dir_age_s = age;
                        r.guards_usable = guards;
                        r.guards_primary = primary;
                        r.vanguards = vanguards;
                        if let Some(n) = relays { r.dir_relays = n; }
                    });
                    tokio::time::sleep(Duration::from_secs(1)).await;
                }
            });
        }
        st::set_svc(st::SVC_CLOCK);
        let t_probe = Instant::now();
        let mut attempt = 0u32;
        let now_ms = loop {
            if stop_task.load(Relaxed) { return Ok(()); }
            attempt += 1;
            // #106: a stop (also the cancel of a reclaim) ends the probe at once.
            let r = if warm_start {
                client.lab_construct()?;
                let cfg = timesync::Probe { lab_fail_first_guard: PROBE_FAIL_FIRST.swap(false, Relaxed), ..Default::default() };
                client::until_stopped(timesync::probe_guards(&client, &tc, &sink, &cfg), &stop_task).await
            } else {
                let prt = live::probe_runtime(platform.clone(), floor_t, origin, SOCKET_SLOTS, counters.clone(), Some(link.clone()))?;
                client::until_stopped(timesync::probe(prt, &tc, &sink, &timesync::Probe::default()), &stop_task).await
            };
            let Some(r) = r else { return Ok(()) };
            match r {
                Ok(ms) => break ms,
                Err(r) => {
                    st::update(|x| x.clock_blocked = st::clock_blocked(r.code()));
                    // Fail closed: no Tor, no stream; try again later.
                    t::set_status(t::STATE_WAITING_TIME, 0, &format!("clock: {r}"));
                    sink.emit(json!({"event":"clock_not_set","attempt":attempt,"reason":r.to_string(),"code":r.code(),
                                     "connects":counters.connects.load(Relaxed),"clock":timesync::status(&tc),"res":sink.resources()}));
                    // #167: the retry's pause (60 s) ends at a stop.
                    if client::until_stopped(tokio::time::sleep(RETRY), &stop_task).await.is_none() { return Ok(()); }
                }
            }
        };
        let _ = now_ms;
        step("clock_accepted");
        // #098: from here the device waits for the stored directory (status).
        st::set_svc(st::SVC_DIR_WAIT);
        // #098: the clock is set: the microdescriptors' thread may rise above the
        // Tokio workers (raised earlier, it slowed the clock's probe by 2 s).
        dirflash::MD_RAISE.store(true, Relaxed);
        // #097: the stored directory's load (and its parse ahead) is joined here.
        let preloaded = dir_load.is_err();
        let (loaded, dirs) = match dir_load {
            Ok(r) => r,
            Err(h) => match client::until_stopped(tokio::task::spawn_blocking(move || h.join()), &stop_task).await {
                Some(j) => j?.map_err(|_| anyhow::anyhow!("directory preload thread panicked"))?,
                // #106: stopped while the load runs (it stops at its next check).
                None => return Ok(()),
            },
        };
        step("dir_joined");
        sink.emit(json!({"event":"dir_loaded","ms":tl.elapsed().as_millis() as u64,"loaded":loaded,"ignored":ignore_dir,
                         "discarded":PRELOAD_DISCARDED.load(Relaxed),"preloaded":preloaded,"store":DIR_STORE.load(Relaxed),"card":CARD_THIS_START.load(Relaxed),
                         "res":sink.resources()}));
        // #103: the preload may already have crossed the start ceiling.
        if crate::alloc::memory_stop() { return Err(ceiling_stop(&sink, "preload")); }
        st::update(|x| x.clock_blocked = st::BLOCKED_NONE);
        publish_clock(&platform, &tc)?;
        CONNECTS_AT_SET.store(counters.connects.load(Relaxed), Relaxed);
        let (g, f) = lock(&tc).kinds();
        sink.emit(json!({"event":"clock_set","warm":warm_start,"probe_ms":t_probe.elapsed().as_millis() as u64,
            "since_start_ms":t0.elapsed().as_millis() as u64,"guard_sources":g,"fallback_sources":f,
            "connects":counters.connects.load(Relaxed),"clock":timesync::status(&tc)}));
        if legacy {
            let (policy, owner, dirs) = (policy.clone(), owner.clone(), dirs.clone());
            let row = tokio::task::spawn_blocking(move || {
                warm::maybe_save(&dirs, &policy, &owner, true, &|| std::thread::sleep(Duration::from_millis(20)))
            }).await?;
            sink.emit(json!({"event":"dir_migrated","row":row}));
        }
        // Bootstrap, with progress for status(). #096: the watcher stays for
        // the whole session (directory updates for simplego_tor_status.h); the
        // transport's status follows it only until the bootstrap returns.
        starting(0, "loading the directory");
        st::set_svc(st::SVC_ARTI);
        let mut events = client.bootstrap_events();
        let booting = Arc::new(AtomicBool::new(true));
        let booting2 = booting.clone();
        let progress = tokio::spawn(async move {
            use futures::StreamExt;
            while let Some(s) = events.next().await {
                st::note_bootstrap(&s);
                if !booting2.load(Relaxed) { continue; }
                let pct = (s.as_frac() * 100.0).round().clamp(0.0, 99.0) as u8;
                if t::status().state != t::STATE_READY { starting(pct, client::phase_of(&s.to_string())); }
            }
        });
        // #099 lab: each directory response is applied as it arrives (requests
        // unchanged), microdescriptors parsed off the executor, a usable
        // directory reported at once (tor-dirmgr `lab::set_stream_apply`).
        arti_client::lab_observe::dir::set_stream_apply(true);
        // #100 lab: the trusted clock's floor also for Arti's downloads: a
        // consensus below it is refused as from a bad cache, so Arti asks
        // another (bounded); the device's own check below stays as it was.
        arti_client::lab_observe::dir::begin_device_floor(lock(&tc).floor_s());
        if STALE_TEST.swap(false, Relaxed) {
            let now_s = (lock(&tc).now_ms(Instant::now()) / 1000).max(0) as u64;
            arti_client::lab_observe::dir::set_consensus_floor(now_s);
            sink.emit(json!({"event":"stale_test","arti_floor_above_device_floor_s":now_s.saturating_sub(lock(&tc).floor_s())}));
        }
        // #099 lab: an LZMA consensus is decoded on its own thread while it
        // arrives (tor-dirclient `lab::set_stream_xz`); #115: at the decode
        // priority (Kconfig; it was the idle priority).
        arti_client::lab_observe::dir::dirclient::set_stream_xz(true, || set_priority(1));
        // #161 lab: a row for every directory response before its body is read or
        // decoded (encoding, path, declared length), and once read before a
        // one-shot decode (wire size).
        #[cfg(feature = "lab")]
        arti_client::lab_observe::dir::dirclient::set_body_row(|r| {
            let enc = ["identity", "deflate", "x-tor-lzma", "x-zstd", "other"][usize::from(r.enc.min(4))];
            crate::sgtor::lossy::line(format_args!("SG82 {}", json!({"event":"dir_body","kind":r.kind,"enc":enc,
                "path":r.path,"wire":r.wire,"clen":r.clen,"ms":boot_ms()})));
        });
        // #175 lab: a row for every cache's answer to a consensus request: its index, the
        // status, and how much newer than the directory in use a consensus that came is.
        #[cfg(feature = "lab")]
        arti_client::lab_observe::dir::set_answer_row(|a| {
            crate::sgtor::lossy::line(format_args!("SG82 {}", json!({"event":"cons_answer","cache":a.cache,"status":a.status,
                "newer_s":a.newer_s,"ms":boot_ms()})));
        });
        step("bootstrap_start");
        // #103: the bootstrap stops at once when the start crosses its ceiling.
        let ceiling_watch = async {
            loop {
                tokio::time::sleep(Duration::from_millis(100)).await;
                if crate::alloc::memory_stop() { return; }
            }
        };
        // #106: and at once on a stop (the cancel of a reclaim): Arti's bootstrap
        // is dropped, the Guard state flushed.
        let boot = tokio::select! {
            b = client::until_stopped(client::bootstrap(&client, &sink, false), &stop_task) => match b {
                // #167: a stop seen inside the directory's work first ends the
                // bootstrap with an error: that is this stop.
                Some(b) if !stop_task.load(Relaxed) => b,
                _ => {
                    progress.abort();
                    // #171: the dropped bootstrap gave the state's lock back: taken again
                    // before the client goes, whose drop stores what only RAM knows (a
                    // Guard confirmed since the last store); written by the session's end.
                    let _ = owner.take_back();
                    sink.emit(json!({"event":"start_stopped","at":"bootstrap","ms":boot_ms()}));
                    return Ok(());
                }
            },
            () = ceiling_watch => { progress.abort(); let _ = owner.take_back(); return Err(ceiling_stop(&sink, "bootstrap")); }
        };
        step("bootstrap_end");
        booting.store(false, Relaxed);
        let boot = match boot { Ok(b) => b, Err(e) => { progress.abort(); let _ = owner.take_back(); return Err(e); } };
        sink.emit(json!({"event":"bootstrapped_tor","since_start_ms":t0.elapsed().as_millis() as u64,"bootstrap_ms":boot.as_millis() as u64}));
        // 3. Ready only inside a verified consensus window (no floor is stored here).
        loop {
            if stop_task.load(Relaxed) { return Ok(()); }
            // #112: the wait for a consensus inside its window (an expired
            // stored one: the new one is downloaded now) stops as the bootstrap
            // does when a block does not fit, instead of retrying until the
            // directory expires.
            let mem_watch = async {
                loop {
                    tokio::time::sleep(Duration::from_millis(100)).await;
                    if crate::alloc::memory_stop() { return; }
                }
            };
            // #167: and on a stop, as the bootstrap's (it was looked at only
            // between two waits: up to 600 s).
            let waited = tokio::select! {
                w = timesync::await_consensus(&client, &tc, &sink, Duration::from_secs(600), &stop_task) => match w {
                    Some(w) => w,
                    None => {
                        progress.abort();
                        sink.emit(json!({"event":"start_stopped","at":"consensus","ms":boot_ms()}));
                        return Ok(());
                    }
                },
                () = mem_watch => { progress.abort(); return Err(ceiling_stop(&sink, "consensus")); }
            };
            match waited {
                Ok(_) => {
                    st::update(|x| x.clock_blocked = st::BLOCKED_NONE);
                    // #100: a floor raised by this consensus applies to Arti's next downloads.
                    arti_client::lab_observe::dir::set_device_floor(lock(&tc).floor_s());
                    break
                }
                Err(r) => {
                    st::update(|x| x.clock_blocked = st::clock_blocked(r.code()));
                    t::set_status(t::STATE_STARTING, 99, &format!("clock: {r}"))
                }
            }
        }
        *lock(&svc().client) = Some(client.clone());
        let gate_client = client.clone();
        let gate_tc = tc.clone();
        let gate: Arc<dyn Fn() -> Result<(), String> + Send + Sync> =
            Arc::new(move || timesync::gate(&gate_client, &gate_tc).map_err(|r| r.to_string()));
        t::install(tokio::runtime::Handle::current(), ArtiConnector::with_gate(client.clone(), gate));
        st::set_svc(st::SVC_READY);
        step("tor_ready");
        arti_client::lab_observe::dir::first::ready();
        #[cfg(feature = "lab")]
        guards_row(&client, &sink, "ready");
        #[cfg(feature = "lab")]
        times_row(&client, &sink, "ready");
        sink.emit(prof_row("ready"));
        if svc().link.is_up() { t::set_status(t::STATE_READY, 100, "ready") }
        else { t::set_status(t::STATE_WAITING_NETWORK, 0, "waiting for the network") }
        // #098 lab: start the home relay's onion connection now (see `warmup`).
        if lock(&WARMUP).is_some() && t::status().state == t::STATE_READY {
            let ws = sink.clone();
            tokio::task::spawn_blocking(move || warmup(ws));
        }
        CONNECTS_AT_READY.store(counters.connects.load(Relaxed), Relaxed);
        sink.emit(json!({"event":"tor_ready","warm":warm_start,"since_start_ms":t0.elapsed().as_millis() as u64,
            "stale_refused":arti_client::lab_observe::dir::stale_refusals(),
            "compact_load":arti_client::lab_observe::dir_pre::compact_load(),
            "stream_load":arti_client::lab_observe::dir_pre::stream_load(),
            "bootstrap_ms":boot.as_millis() as u64,"utc_ms":lock(&tc).now_ms(Instant::now()),
            "connects":counters.connects.load(Relaxed),"observe":warm::observe(),"res":sink.resources()}));
        board::stacks(11);
        // #103: the ceiling is for the start only; what the start alone needed goes.
        let (ceil, _) = crate::alloc::ceiling();
        sink.emit(json!({"event":"start_peak","heap_peak":crate::alloc::heap().peak,"ceiling":ceil}));
        // #109 lab: the directory stages of the start with the heap peak before
        // each, the peak since the last one, and the deflated texts.
        #[cfg(feature = "lab")]
        sink.emit(json!({"event":"start_stages","stages":board::stage_log(),"peak_since_last":crate::alloc::stage_take(),
            "pack":arti_client::lab_observe::dir_pack::stats(),"ms":boot_ms()}));
        crate::alloc::set_ceiling(0);
        release_start_memory();

        // 4. Snapshot thread: every newer consensus is saved (the bootstrap's too).
        let snap_stop = Arc::new(AtomicBool::new(false));
        let snap = {
            let (snap_stop, policy, owner, sink, dirs) = (snap_stop.clone(), policy.clone(), owner.clone(), sink.clone(), dirs.clone());
            // #112: its own name, the Kconfig priority and core (FreeRTOS).
            board::thread_next(c"tor-dirsnap", stack_dirsnap());
            std::thread::Builder::new().name("dirsnap".into()).stack_size(stack_dirsnap()).spawn(move || {
                let _live = crate::stopped::live();
                let _low = lower_here();
                // #169: a stop ends the pause below at once.
                crate::stopped::set_saver(Some(std::thread::current()));
                let _saver = scopeguard(|| crate::stopped::set_saver(None));
                let pause = || std::thread::sleep(Duration::from_millis(20));
                // #158 LAB: a forced save asked from the console (kept until it ran).
                #[cfg_attr(not(feature = "lab"), allow(unused_mut))]
                let mut force = false;
                let mut next = Instant::now() + Duration::from_secs(20);
                let mut deferred = 0u32;
                let mut waited = 0u32;
                let mut gate_deferred = 0u32;
                let mut seen_complete = arti_client::lab_observe::dir::COMPLETE.load(Relaxed);
                let held_from = Instant::now();
                while !snap_stop.load(Relaxed) {
                    { let _t = stop_scope("save_pause"); std::thread::park_timeout(Duration::from_millis(500)); }
                    // #169: nothing is looked up after a stop (the store may be busy).
                    if saver_stopped() { break; }
                    let _t = stop_scope("save_check");
                    // #153: the start's own work is done once its microdescriptors
                    // are in and its save ran (or is not due): a refresh due
                    // meanwhile was held (tor-dirmgr lab::START_WORK) until now.
                    if arti_client::lab_observe::dir::START_WORK.load(Relaxed) {
                        use tor_netdir::MdReceiver as _;
                        let md_left = arti_client::lab_observe::dir_pre::current_netdir().map_or(usize::MAX, |nd| nd.n_missing());
                        // #175: or not fetched any more (the refresh that replaces it waits here for us).
                        let md_left = if arti_client::lab_observe::dir::GIVEN_UP.load(Relaxed) { 0 } else { md_left };
                        if md_left == 0 && warm::save_due(&policy, false) == warm::Due::Nothing {
                            arti_client::lab_observe::dir::START_WORK.store(false, Relaxed);
                            sgtor_release_start_memory();
                            // #158: from now on a directory is live: a refresh's
                            // downloaded consensus decodes with a 512 KiB read-back
                            // cache (2 MiB at a start, set again by the next start's load).
                            arti_client::lab_observe::dir::dirclient_card::set_cache(REFRESH_BODY_CACHE);
                            let h = &arti_client::lab_observe::dir::START_HELD;
                            // #156: `refresh_waiting`: a refresh was held until now (it
                            // goes on within 0.5 s); `refresh_held[0]` counts it already.
                            sink.emit(json!({"event":"start_work_released","ms":held_from.elapsed().as_millis() as u64,
                                "refresh_held":[h[0].load(Relaxed), h[1].load(Relaxed), h[2].load(Relaxed)],
                                "refresh_waiting":arti_client::lab_observe::dir::START_WAITING.load(Relaxed),
                                "body_cache":arti_client::lab_observe::dir::dirclient_card::cache()}));
                        }
                    }
                    let complete = arti_client::lab_observe::dir::COMPLETE.load(Relaxed);
                    let after_update = complete != seen_complete;
                    seen_complete = complete;
                    #[cfg(feature = "lab")]
                    if LAB_SAVE_NOW.swap(false, Relaxed) { force = true; }
                    if !after_update && !force && Instant::now() < next { continue; }
                    // (free, lowest free since boot, largest free block, failures)
                    let (free, _, largest, _) = board::psram();
                    if crate::alloc::save_place::region_present() {
                        // #120: with a region the save works in the region's text
                        // place; it waits only while a start or refresh holds that
                        // place, and runs right after (checked every 0.5 s).
                        // #121: only when a save is due (decided without the place).
                        // #145: and only when the directory before the one in use is
                        // gone and the region has room (a refresh's old and new
                        // directories are never both live during a save); else put
                        // off with a row naming the reason (the first and every
                        // tenth), checked again in 5 s.
                        if warm::save_due(&policy, force) != warm::Due::Nothing {
                            let dirs_live = tor_netdir::compact::lab_live_dirs();
                            if let Some(reason) = warm::save_gate_145(dirs_live, free, largest) {
                                gate_deferred += 1;
                                next = Instant::now() + Duration::from_secs(5);
                                if gate_deferred % 10 == 1 {
                                    sink.emit(json!({"event":"dir_save_deferred","reason":reason,"dirs_live":dirs_live,
                                                     "psram":[free, largest],
                                                     "need":[warm::SAVE_GATE_FREE_145, warm::SAVE_GATE_LARGEST_145],
                                                     "deferred_145":gate_deferred}));
                                }
                                continue;
                            }
                        }
                        if warm::save_due(&policy, force) != warm::Due::Nothing && !crate::alloc::save_place::idle() {
                            waited += 1; next = Instant::now(); continue;
                        }
                    } else if !warm::save_room(free, largest, crate::alloc::one::on())
                        || (warm::save_due(&policy, force) == warm::Due::Save && !save_fits_now()) {
                        next = Instant::now() + Duration::from_secs(60);
                        deferred += 1;
                        // #135: a due save put off by the filter shows (#134's C
                        // was put off at every check for 26 min without a row):
                        // the first time and every tenth.
                        if deferred % 10 == 1 && warm::save_due(&policy, false) == warm::Due::Save {
                            let need = warm::save_need(crate::alloc::one::on());
                            sink.emit(json!({"event":"dir_save_deferred","reason":"low memory","psram":[free, largest],
                                             "need":[need.0, need.1],"deferred_low_memory":deferred}));
                        }
                        continue;
                    }
                    next = Instant::now() + Duration::from_secs(60);
                    let forced = force;
                    if saver_stopped() { break; }
                    let _t = stop_scope("save_run");
                    if let Some(mut row) = warm::maybe_save(&dirs, &policy, &owner, forced, &pause) {
                        // Taken between the check and the save: check again shortly.
                        if row["event"] == "dir_save_waiting" { next = Instant::now(); waited += 1; continue; }
                        force = false;
                        row["forced"] = json!(forced);
                        row["waited_text_place"] = json!(waited);
                        row["deferred_145"] = json!(gate_deferred);
                        row["dirs_live"] = json!(tor_netdir::compact::lab_live_dirs());
                        row["deferred_low_memory"] = json!(deferred);
                        row["psram_before"] = json!([free, largest]);
                        row["need"] = { let n = warm::save_need(crate::alloc::one::on()); json!([n.0, n.1]) };
                        row["res"] = sink.resources();
                        row["flash"] = board::flash_stats();
                        #[cfg(feature = "lab")]
                        { row["save_gaps"] = save_gaps(); }
                        sink.emit(row);
                    }
                }
            })?
        };
        let mut next_res = Instant::now() + RES_INTERVAL;
        let mut next_tick = Instant::now() + Duration::from_secs(60);
        // #175: looks for a connection that stands, until one does or the limit ends the hold.
        let ready_at = Instant::now();
        let mut next_look = ready_at;
        let mut hold_told = false;
        let mut next_reest = Instant::now() + REESTIMATE;
        let mut last_reest = Instant::now();
        let mut connects_row = Some(Instant::now() + Duration::from_secs(120));
        let mut gate_ok = true;
        let mut tag = 0u32;
        while !stop_task.load(Relaxed) {
            // #158: 50 ms (was 200): the stop is seen sooner.
            // #169: and at once (`stopped::wake`).
            if crate::stopped::pause(&stop_task, Duration::from_millis(50)).await { break; }
            let now = Instant::now();
            if now >= next_look {
                use arti_client::lab_observe::dir::first;
                next_look = now + Duration::from_millis(250);
                if first::waits() && t::a_connection_stands() {
                    first::stands();
                    sink.emit(json!({"event":"first_connection","after_ready_ms":now.duration_since(ready_at).as_millis() as u64}));
                }
                if !hold_told && first::holding() {
                    hold_told = true;
                    sink.emit(json!({"event":"refresh_hold","end":null,"after_ready_ms":now.duration_since(ready_at).as_millis() as u64}));
                }
                if let Some(h) = first::take_held() {
                    let end = match h.end { first::End::Stands => "connection", first::End::Limit => "limit", first::End::Urgent => "urgent", first::End::Stopped => "stopped" };
                    sink.emit(json!({"event":"refresh_hold","end":end,"waited_ms":h.waited_ms,"after_ready_ms":h.after_ready_ms,"ms":boot_ms()}));
                }
            }
            if now >= next_res {
                next_res += RES_INTERVAL;
                tag += 1;
                sgtor_service_report(tag);
                #[cfg(feature = "lab")]
                times_row(&client, &sink, "tick");
            }
            if connects_row.is_some_and(|t| now >= t) {
                connects_row = None;
                sink.emit(json!({"event":"start_connects","warm":warm_start,"at_clock_set":CONNECTS_AT_SET.load(Relaxed),
                    "at_ready":CONNECTS_AT_READY.load(Relaxed),"ready_plus_120s":counters.connects.load(Relaxed),
                    "failed":counters.failed.load(Relaxed),"chan_built":arti_client::lab_observe::chan::built()}));
                let rows = std::mem::take(&mut *lock(&keep.kept));
                sink.emit(json!({"event":"start_summary","rows":rows}));
            }
            if now >= next_tick {
                next_tick += Duration::from_secs(60);
                // Follow a slew: platform clock, libc and core (steps of at most 30 ms).
                let left = lock(&tc).slew_left_ms(now);
                if left != 0 || tag % 10 == 0 { let _ = publish_clock(&platform, &tc); }
                let (ms, ready) = { let c = lock(&tc); (c.now_ms(now), c.ready().is_ok()) };
                sink.emit(json!({"event":"tick_clock","utc_ms":ms,"ready":ready,"slew_left_ms":left}));
                // The window check of every stream, also as the status.
                let g = timesync::gate(&client, &tc);
                if g.is_ok() != gate_ok {
                    gate_ok = g.is_ok();
                    sink.emit(json!({"event":"clock_gate","ok":gate_ok,"reason":g.as_ref().err().map(|r| r.to_string()),
                                     "clock":timesync::status(&tc)}));
                    st::update(|x| x.clock_blocked = g.as_ref().err().map_or(st::BLOCKED_NONE, |r| st::clock_blocked(r.code())));
                    if !gate_ok { t::set_status(t::STATE_STARTING, 99, &format!("clock: {}", g.err().map(|r| r.to_string()).unwrap_or_default())); }
                    else if svc().link.is_up() { t::set_status(t::STATE_READY, 100, "ready") }
                }
            }
            if now >= next_reest || REEST_NOW.swap(false, Relaxed) {
                next_reest = now + REESTIMATE;
                let (r, mut row) = timesync::reestimate(&tc, last_reest);
                if r.is_ok() { let _ = publish_clock(&platform, &tc); }
                last_reest = now;
                row["event"] = json!("clock_reestimate");
                row["res"] = sink.resources();
                sink.emit(row);
            }
        }
        #[cfg(feature = "lab")]
        times_row(&client, &sink, "stop");
        // Stop: streams end, nothing new is saved, the Guard state is flushed.
        stop_step(0);
        progress.abort();
        t::uninstall();
        *lock(&svc().client) = None;
        snap_stop.store(true, Relaxed);
        // #158: a save never holds the stop: it ends at its next chunk (raised
        // to Tor's priority by the stop) while the Guard state is flushed here;
        // the snapshot thread is joined after the flush (was before it).
        raise_lowered();
        stop_step(1);
        // #169: the circuit manager's state first (Guards changed since the last store). The service's
        // thread began it at the stop (`EarlyStore`), also while both workers were busy; else it is done
        // here. #172: in RAM only; the session's last write takes it to flash, the one write of a stop.
        let flush = loop {
            if let Some((c, o)) = lock(&early_session).take() {
                break if early_store_on() { early_store(&c, &o) } else { owner.flush().map_err(|e| e.to_string()) };
            }
            if let Some(r) = lock(&early_result).take() { break r; }
            tokio::time::sleep(Duration::from_millis(5)).await;
        };
        stop_step(2);
        // #167: not on a blocking thread: with both busy (a parse, a diff) the
        // join queued behind them.
        while !snap.is_finished() { tokio::time::sleep(Duration::from_millis(10)).await; }
        let _ = snap.join();
        stop_step(3);
        // #169: short (115,200 baud): the resources follow in `tor_thread_end`.
        let policy_row = policy.lock().map(|p| json!({"saves":p.saves,"failures":p.failures,"last_va":p.last_va})).unwrap_or(Value::Null);
        sink.emit(json!({"event":"tor_stopping","flush_ok":flush.is_ok(),"dir":policy_row,"transport":t::counters_json()}));
        stop_step(4);
        drop(owner);
        stop_step(5);
        drop(client);
        stop_step(6);
        Ok::<_, anyhow::Error>(())
    });
    let result = tokio_rt.block_on(async {
        loop {
            tokio::select! {
                biased;
                r = &mut task => break r,
                stopped = crate::stopped::pause(&stop, Duration::from_secs(3600)) => if stopped { break early_store_thread(&early_client, &early_done, &mut task).await; }
            }
        }
    }).unwrap_or_else(|e| Err(anyhow::anyhow!("Tor task: {e}")));
    *lock(&early_client) = None;
    stop_step(7);
    // #106: on a stop, blocking work still running (a parse) is not waited for
    // long; it ends on its own.
    tokio_rt.shutdown_timeout(if stop.load(Relaxed) { Duration::from_millis(200) } else { Duration::from_secs(3) });
    // #171: a device's open that was about to use the client lets it go first.
    let _ = t::client_let_go(Duration::from_secs(1));
    // #170: every task of Tor has been dropped, the circuit manager too (its drop
    // stores its state): what changed since the early store goes to flash now, in one
    // write; nothing if nothing did. A thread that outlived the shutdown writes its
    // change at once from here on.
    if let Some(owner) = lock(&last_owner).take() {
        // Also if the state's lock was given back meanwhile (`last_write`).
        // The Phone hears of it only if the write failed.
        match owner.last_write() {
            Err(_) => sink.emit(json!({"event":"state_last","ok":false})),
            #[cfg(feature = "lab")]
            Ok(writes) => sink.emit(json!({"event":"state_last","ok":true,"writes":writes,
                                                  "since_stop":tor_persist::LAB_WRITES.load(Relaxed).wrapping_sub(WRITES_AT_STOP.load(Relaxed))})),
            #[cfg(not(feature = "lab"))]
            Ok(_) => {}
        }
    }
    stop_step(8);
    *lock(&s.clock) = None;
    drop(state);
    board::stacks(13);
    result
}

/// #171 LAB: whether this session uses the Guards of the one before: [read from the
/// store as left, the Guard in use, the primary Guards], 1 same, 0 not same, -1
/// nothing to compare. Counts only, never an identity.
#[cfg(feature = "lab")]
fn guards_row<R: tor_rtcompat::Runtime>(client: &arti_client::TorClient<R>, sink: &Arc<dyn client::Sink>, at: &str) {
    if let Some((same, counts)) = client.lab_guards_same() {
        sink.emit(json!({"event":"guards_same","at":at,"loaded":same[0],"in_use":same[1],"primary":same[2],"counts":counts}));
    }
}

/// #175 LAB: Arti's circuit times: how many it has seen (it needs 100), whether its first
/// ones are still in use, and the time it allows for a three-hop circuit now.
#[cfg(feature = "lab")]
fn times_row<R: tor_rtcompat::Runtime>(client: &arti_client::TorClient<R>, sink: &Arc<dyn client::Sink>, at: &str) {
    if let Some((seen, learning, base)) = client.lab_times() {
        sink.emit(json!({"event":"circ_times","at":at,"seen":seen,"learning":learning,"base_ms":base.as_millis() as u64,"ms":boot_ms()}));
    }
}

/// #169 LAB: the early store of the Guard state (`torstopoff 8` switches it off).
fn early_store_on() -> bool {
    #[cfg(feature = "lab")]
    if arti_client::lab_observe::prof::stoptrace::off() & 8 != 0 { return false; }
    true
}

/// #169: stores the client's state as the drop of its circuit manager does. #172: it
/// is staged in RAM, as what changes later is, and written once by the session's end
/// (`last_write`): a write here too made two of about 0.45 s each (the stops of #171
/// later than 2 s). Until that one write a crash loses what only RAM knew, never a
/// Guard in use (written before its use). The drop's own store stays.
fn early_store<R: tor_rtcompat::Runtime>(client: &arti_client::TorClient<R>, owner: &tor_persist::DurableStateMgr) -> Result<(), String> {
    owner.hold_writes().map_err(|e| e.to_string())?;
    client.lab_store_state().map(|_| ())
}

/// #169: the stop is set: `early_store` on a thread of its own at once (the
/// session's own look comes when a worker of the runtime is free, up to a second
/// later under a load), then the session's end. Without memory for the thread the
/// session does it.
async fn early_store_thread<R: tor_rtcompat::Runtime, T>(
    client: &Arc<Mutex<Option<(Arc<arti_client::TorClient<R>>, tor_persist::DurableStateMgr)>>>, done: &Arc<Mutex<Option<Result<(), String>>>>,
    task: &mut tokio::task::JoinHandle<T>,
) -> Result<T, tokio::task::JoinError> {
    let mut thread = None;
    let taken = if early_store_on() { lock(client).take() } else { None };
    if let Some((c, o)) = taken {
        // Kept until the thread runs: a spawn that fails gives them back.
        let hand = Arc::new(Mutex::new(Some((c, o))));
        let (h, d) = (hand.clone(), done.clone());
        board::thread_next(c"tor-flush", 48 * 1024);
        match std::thread::Builder::new().name("flush".into()).stack_size(48 * 1024).spawn(move || {
            let _live = crate::stopped::live();
            let Some((c, o)) = lock(&h).take() else { return };
            let r = early_store(&c, &o);
            #[cfg(feature = "lab")]
            guards_row(&c, &svc().sink, "stop");
            drop((c, o));
            *lock(&d) = Some(r);
        }) {
            Ok(t) => thread = Some(t),
            Err(_) => { let back = lock(&hand).take(); *lock(client) = back; }
        }
    }
    let r = task.await;
    if let Some(t) = thread { let _ = t.join(); }
    r
}

/// #112 LAB: the longest stretch a Tor thread ran between two yields (ms) and
/// the yields made, from the directory work's yield points.
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_yield(out: *mut u32, n: usize) -> usize {
    let (ms, yields) = arti_client::lab_observe::prof::yielding::longest_stretch_ms();
    if out.is_null() || n < 2 { return 0; }
    // SAFETY: the caller gives room for n values.
    unsafe { *out = ms; *out.add(1) = yields; }
    if n >= 3 { unsafe { *out.add(2) = u32::from(arti_client::lab_observe::prof::yielding::cpu_measured()); } }
    n.min(3)
}
