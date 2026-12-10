//! Device lifecycle of the SimpleGo Tor transport on the ESP32-P4 (#086,
//! LAB ONLY): `simplego_tor_start/stop/network_changed` (simplego_tor.h).
//!
//! `sgtor_service_start` spawns the "tor" thread, which does what the #084
//! session did before its stream tests, and then serves the transport:
//!
//! 1. waits for a clock the core's policy calls PLAUSIBLE (WAITING_TIME),
//! 2. opens the durable Guard state (never provisions: a board without one
//!    stays FAILED), refuses a clock behind the stored lower bound,
//! 3. preloads the newest directory slot (Arti validates it on load),
//! 4. builds the client, bootstraps (STARTING with progress, or
//!    WAITING_NETWORK while the station has no IP), installs the Arti
//!    connector and reports READY,
//! 5. keeps the directory snapshot thread, the update watcher and a resource
//!    row every 60 s, until `sgtor_service_stop`.
//!
//! Stop ends every stream (`CLOSED`), cancels opens, saves nothing new,
//! flushes the Guard state and drops the client and its runtime.
use super::arti::ArtiConnector;
use super::transport as t;
use crate::board::{self, Board};
use crate::{client, dirflash, live, warm, wire};
use serde_json::{Value, json};
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant, UNIX_EPOCH};
use tor_rtcompat::tokio::{PlatformTime, Source};

unsafe extern "C" {
    /// Wall-clock ms if sg_time says PLAUSIBLE or better, else -1.
    fn simplego_tor_utc_ms() -> i64;
}

const SOCKET_SLOTS: usize = 8;
const MEMORY_MAX: usize = 8 * 1024 * 1024;
const DIR_INTERVAL: Duration = Duration::from_secs(600);
const SAVE_MIN_PSRAM: i64 = 5 * 1024 * 1024;
const RES_INTERVAL: Duration = Duration::from_secs(60);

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
}

fn svc() -> &'static Svc {
    static S: OnceLock<Svc> = OnceLock::new();
    S.get_or_init(|| {
        let link = wire::Link::new(false);
        let wire = Arc::new(wire::Counters::default());
        let sink: Arc<dyn client::Sink> = Arc::new(Board { wire: wire.clone(), link: link.clone(), start: Instant::now() });
        Svc { running: Mutex::new(None), link, wire, sink, client: Mutex::new(None) }
    })
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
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
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_start() -> i32 {
    let s = svc();
    let mut r = lock(&s.running);
    if let Some(run) = r.as_ref() {
        if !run.thread.is_finished() { return 0; }
        r.take();
    }
    let stop = Arc::new(AtomicBool::new(false));
    let stop2 = stop.clone();
    t::set_status(t::STATE_WAITING_TIME, 0, "waiting for a trusted clock");
    let thread = std::thread::Builder::new().name("tor".into()).stack_size(48 * 1024).spawn(move || {
        let sink = svc().sink.clone();
        let rc = match session(stop2) {
            Ok(()) => { t::set_status(t::STATE_OFF, 0, "Tor off"); 0 }
            Err(e) => {
                let text = format!("{e:#}");
                sink.emit(json!({"event":"tor_failed","error":text,"res":sink.resources()}));
                t::uninstall();
                t::set_status(t::STATE_FAILED, 0, &text);
                1
            }
        };
        sink.emit(json!({"event":"tor_thread_end","rc":rc,"res":sink.resources()}));
    });
    match thread {
        Ok(thread) => { *r = Some(Running { stop, thread }); 0 }
        Err(_) => { t::set_status(t::STATE_FAILED, 0, "cannot start the Tor thread"); -1 }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_stop(timeout_ms: u32) -> i32 {
    let s = svc();
    let run = lock(&s.running).take();
    let Some(run) = run else { return 0 };
    run.stop.store(true, Relaxed);
    // Streams end now, not when the thread gets to it.
    t::uninstall();
    let end = Instant::now() + Duration::from_millis(u64::from(timeout_ms));
    while !run.thread.is_finished() && Instant::now() < end { std::thread::sleep(Duration::from_millis(20)); }
    if run.thread.is_finished() {
        let _ = run.thread.join();
        t::set_status(t::STATE_OFF, 0, "Tor off");
        0
    } else {
        // Keep the handle: a later start waits for this one to finish.
        *lock(&s.running) = Some(run);
        t::TIMEOUT
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_link(up: bool) {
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
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_service_check_targets() {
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
    let s = svc();
    let st = t::status();
    s.sink.emit(json!({"event":"tor_res","tag":tag,"state":st.state,"progress":st.progress,
        "transport":t::counters_json(),"observe":warm::observe(),"res":s.sink.resources()}));
}

fn session(stop: Arc<AtomicBool>) -> anyhow::Result<()> {
    let s = svc();
    let sink = s.sink.clone();
    // 1. A clock the core's policy accepts.
    let utc_ms = loop {
        if stop.load(Relaxed) { return Ok(()); }
        let ms = unsafe { simplego_tor_utc_ms() };
        if ms > 0 { break ms; }
        std::thread::sleep(Duration::from_secs(1));
    };
    starting(0, "loading state");
    arti_client::lab_observe::dir::dirclient::DEFLATE_ONLY.store(true, Relaxed);
    let _ = tracing_subscriber::fmt().with_max_level(tracing::Level::INFO).with_ansi(false)
        .without_time().with_target(true).try_init();
    let clock = Arc::new(PlatformTime::cold(true));
    clock.update(utc_ms, Source::Manual, false)?;
    let _ = futures_rustls::rustls::crypto::ring::default_provider().install_default();
    let t0 = Instant::now();
    sink.emit(json!({"event":"tor_start","lab_only":true,"res":sink.resources()}));
    board::stacks(10);

    // 2. Durable state (warm only) and the lower time bound.
    let state = warm::open_state(false)?;
    let now = UNIX_EPOCH + Duration::from_millis(utc_ms as u64);
    let floor = warm::check_floor(&state, now)?;
    let guards = warm::guard_fingerprint(&state)?;
    sink.emit(json!({"event":"guards_loaded","floor":floor,"present":guards.is_some(),
        "sample":guards.as_ref().map(|g| g.0),"confirmed":guards.as_ref().map(|g| g.1),"hash":guards.as_ref().map(|g| g.2.clone())}));

    // 3. Directory slot.
    starting(0, "loading the directory");
    let tl = Instant::now();
    let (loaded, dirs) = std::thread::Builder::new().name("dirload".into()).stack_size(48 * 1024)
        .spawn(|| { unsafe { board::tor_lower_priority() }; dirflash::load(Arc::new(dirflash::Board)) })?
        .join().map_err(|_| anyhow::anyhow!("directory load thread panicked"))?;
    sink.emit(json!({"event":"dir_loaded","ms":tl.elapsed().as_millis() as u64,"loaded":loaded,"res":sink.resources()}));
    let legacy = loaded.slot.is_some() && loaded.format < 3;
    let policy = Arc::new(Mutex::new(warm::DirPolicy {
        interval: DIR_INTERVAL, last_va: if loaded.slot.is_some() { loaded.newest_va } else { 0 },
        last_save: loaded.slot.map(|_| Instant::now()), saves: 0, failures: 0 }));

    let tokio_rt = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2).max_blocking_threads(2).thread_stack_size(200 * 1024)
        .on_thread_start(|| unsafe { board::tor_lower_priority() })
        .enable_time().build()?;
    let handle = tokio_rt.handle().clone();
    let run_sink = sink.clone();
    let counters = s.wire.clone();
    let link = s.link.clone();
    let stop_task = stop.clone();
    let task = tokio_rt.spawn(async move {
        let sink = run_sink;
        let watch_sink = sink.clone();
        tokio::spawn(async move { board::watch_updates(watch_sink).await });
        let rt = live::runtime(clock.clone(), SOCKET_SLOTS, counters, Some(link))?;
        let client = warm::build(rt, Some(MEMORY_MAX))?;
        let owner = client.lab_statemgr();
        if legacy {
            let (policy, owner, dirs) = (policy.clone(), owner.clone(), dirs.clone());
            let row = tokio::task::spawn_blocking(move || {
                warm::maybe_save(&dirs, &policy, &owner, true, &|| std::thread::sleep(Duration::from_millis(20)))
            }).await?;
            sink.emit(json!({"event":"dir_migrated","row":row}));
        }
        // 4. Bootstrap, with progress for status().
        let mut events = client.bootstrap_events();
        let progress = tokio::spawn(async move {
            use futures::StreamExt;
            while let Some(st) = events.next().await {
                let pct = (st.as_frac() * 100.0).round().clamp(0.0, 99.0) as u8;
                if t::status().state != t::STATE_READY { starting(pct, client::phase_of(&st.to_string())); }
            }
        });
        let boot = client::bootstrap(&client, &sink, false).await;
        progress.abort();
        let boot = boot?;
        *lock(&svc().client) = Some(client.clone());
        t::install(tokio::runtime::Handle::current(), ArtiConnector::new(client.clone()));
        if svc().link.is_up() { t::set_status(t::STATE_READY, 100, "ready") }
        else { t::set_status(t::STATE_WAITING_NETWORK, 0, "waiting for the network") }
        sink.emit(json!({"event":"tor_ready","since_start_ms":t0.elapsed().as_millis() as u64,
            "bootstrap_ms":boot.as_millis() as u64,"observe":warm::observe(),"res":sink.resources()}));
        board::stacks(11);

        // 5. Snapshot thread (as in #084) and the resource rows.
        let snap_stop = Arc::new(AtomicBool::new(false));
        let snap = {
            let (snap_stop, policy, owner, sink, dirs) = (snap_stop.clone(), policy.clone(), owner.clone(), sink.clone(), dirs.clone());
            std::thread::Builder::new().name("dirsnap".into()).stack_size(48 * 1024).spawn(move || {
                unsafe { board::tor_lower_priority() };
                let pause = || std::thread::sleep(Duration::from_millis(20));
                let mut next = Instant::now() + Duration::from_secs(20);
                let mut deferred = 0u32;
                while !snap_stop.load(Relaxed) {
                    std::thread::sleep(Duration::from_millis(500));
                    if Instant::now() < next { continue; }
                    next = Instant::now() + Duration::from_secs(60);
                    let (free, _, _, _) = board::psram();
                    if free < SAVE_MIN_PSRAM { deferred += 1; continue; }
                    if let Some(mut row) = warm::maybe_save(&dirs, &policy, &owner, false, &pause) {
                        row["deferred_low_memory"] = json!(deferred);
                        row["res"] = sink.resources();
                        row["flash"] = board::flash_stats();
                        sink.emit(row);
                    }
                }
            })?
        };
        let mut next_res = Instant::now() + RES_INTERVAL;
        let mut tag = 0u32;
        while !stop_task.load(Relaxed) {
            tokio::time::sleep(Duration::from_millis(200)).await;
            if Instant::now() >= next_res {
                next_res += RES_INTERVAL;
                tag += 1;
                sgtor_service_report(tag);
            }
        }
        // Stop: streams end, nothing new is saved, the Guard state is flushed.
        t::uninstall();
        *lock(&svc().client) = None;
        snap_stop.store(true, Relaxed);
        let _ = tokio::task::spawn_blocking(move || snap.join()).await;
        let flush = owner.flush().map_err(|e| e.to_string());
        let policy_row = policy.lock().map(|p| json!({"saves":p.saves,"failures":p.failures,"last_va":p.last_va})).unwrap_or(Value::Null);
        sink.emit(json!({"event":"tor_stopping","flush_ok":flush.is_ok(),"dir":policy_row,"transport":t::counters_json(),
            "observe":warm::observe(),"res":sink.resources()}));
        drop(owner);
        drop(client);
        Ok::<_, anyhow::Error>(())
    });
    let _ = handle;
    let result = tokio_rt.block_on(task).unwrap_or_else(|e| Err(anyhow::anyhow!("Tor task: {e}")));
    tokio_rt.shutdown_timeout(Duration::from_secs(3));
    drop(state);
    board::stacks(13);
    result
}
