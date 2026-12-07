use std::io;
use std::sync::{Arc, LazyLock};
use std::time::{Duration, Instant, UNIX_EPOCH};
use tor_rtcompat::{SleepProvider, ToplevelBlockOn, tokio::{OfflineRuntime, PlatformTime, Source, Validity}};
use libsqlite3_sys as sql;

static CLOCK: LazyLock<Arc<PlatformTime>> = LazyLock::new(|| Arc::new(PlatformTime::cold(true)));
unsafe extern "C" {
    fn platform_entropy_calls() -> u32;
    fn platform_entropy_fill(out: *mut u8, len: usize);
    fn getentropy(out: *mut u8, len: usize) -> i32;
    #[cfg(feature="platform-fault")]
    fn platform_arm_stuck_source();
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn platform_julian_ms(out: *mut i64) -> i32 {
    let snap = CLOCK.snapshot();
    if snap.validity != Validity::Trusted { return sql::SQLITE_IOERR; }
    let Some(ms) = snap.utc.and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .and_then(|d| i64::try_from(d.as_millis()).ok())
        .and_then(|n| n.checked_add(210866760000000)) else { return sql::SQLITE_IOERR; };
    unsafe { *out = ms; }
    sql::SQLITE_OK
}

fn require(ok: bool, msg: &'static str) -> io::Result<()> {
    if ok { Ok(()) } else { Err(io::Error::other(msg)) }
}

fn counted(name: &std::ffi::CStr, op: impl FnOnce()) -> io::Result<()> {
    let before = unsafe { platform_entropy_calls() };
    op();
    let delta = unsafe { platform_entropy_calls() } - before;
    require(delta > 0, "entropy bypass")?;
    super::event(name, i64::from(delta));
    Ok(())
}

pub fn exercise() -> io::Result<()> {
    use rand08::RngCore;
    use rand10::Rng;
    let mut buf = [0u8; 32];
    let mut latency = Duration::ZERO;
    counted(c"getrandom02", || {
        let start = Instant::now();
        getrandom02::getrandom(&mut buf).unwrap();
        latency = start.elapsed();
    })?;
    super::event(c"first_fill_us", latency.as_micros() as i64);
    counted(c"getrandom04", || getrandom04::fill(&mut buf).unwrap())?;
    #[cfg(target_os="espidf")]
    counted(c"native_getentropy", || assert_eq!(unsafe { getentropy(buf.as_mut_ptr(), buf.len()) }, 0))?;
    #[cfg(target_os="espidf")]
    counted(c"std_seed", || { std::hint::black_box(std::hash::RandomState::new()); })?;
    counted(c"rand08_seed", || rand08::thread_rng().fill_bytes(&mut buf))?;
    counted(c"rand10_seed", || rand10::rng().fill_bytes(&mut buf))?;
    counted(c"arti_ed25519_seed", || {
        use rand10::SeedableRng;
        let mut rng = rand10::rngs::StdRng::try_from_rng(&mut getrandom04::SysRng).unwrap();
        let key = tor_llcrypto::pk::ed25519::Keypair::generate(&mut rng);
        std::hint::black_box(key);
    })?;
    #[cfg(feature="platform-fault")]
    {
        unsafe { platform_arm_stuck_source() };
        getrandom04::fill(&mut buf).unwrap();
        rand10::rng().fill_bytes(&mut buf);
        return Err(io::Error::other("cached output after fatal"));
    }
    #[cfg(not(feature="platform-fault"))]
    with_sqlite_arena()
}

// The memory owner outlives every VFS callback and SQLite's shutdown.
fn with_sqlite_arena() -> io::Result<()> {
    const BYTES: usize = 1536 * 1024;
    let mut arena = Vec::<u64>::new();
    arena.try_reserve_exact(BYTES / 8).map_err(io::Error::other)?;
    let ptr = arena.as_mut_ptr().cast::<std::ffi::c_void>();
    #[cfg(target_os="espidf")]
    require(unsafe { super::lab_external(ptr.cast()) } == 1, "SQLite arena placement")?;
    require(unsafe { sql::sqlite3_config(sql::SQLITE_CONFIG_HEAP, ptr, BYTES as i32, 64_i32) } == 0, "SQLite heap")?;
    let result = calendar_and_workers();
    if unsafe { sql::sqlite3_shutdown() } != 0 || unsafe {
        sql::sqlite3_config(sql::SQLITE_CONFIG_HEAP, std::ptr::null_mut::<std::ffi::c_void>(), 0_i32, 64_i32)
    } != 0 {
        std::mem::forget(arena);
        return Err(io::Error::other("SQLite heap release"));
    }
    result
}

fn calendar_and_workers() -> io::Result<()> {
    // SQLite registers only the private, memory-only VFS. No persistent client namespace.
    let vfs = unsafe { sql::sqlite3_vfs_find(std::ptr::null()) };
    require(!vfs.is_null() && unsafe { std::ffi::CStr::from_ptr((*vfs).zName) == c"lab-memory-only" }, "VFS")?;
    let time = |ms: &mut i64| unsafe { ((*vfs).xCurrentTimeInt64.unwrap())(vfs, ms) };
    let mut ms = -1;
    require(time(&mut ms) == sql::SQLITE_IOERR && ms == -1, "cold SQLite UTC")?;
    let mut buf = [0u8; 32];
    counted(c"sqlite_rng", || assert_eq!(unsafe {
        ((*vfs).xRandomness.unwrap())(vfs, 32, buf.as_mut_ptr().cast())
    }, 32))?;
    require(OfflineRuntime::create_platform(CLOCK.clone()).is_err(), "cold runtime")?;
    const SEED: i64 = 2_147_483_648_000;
    CLOCK.update(SEED, Source::Manual, false)?;
    let rt = OfflineRuntime::create_platform(CLOCK.clone())?;
    let lower = UNIX_EPOCH + Duration::from_millis(SEED as u64);
    let valid = lower..(lower + Duration::from_secs(60));
    require(rt.platform_validity_check(valid.clone())?.publish()?, "validity interval")?;
    let stale = rt.platform_validity_check(valid.clone())?;
    require(time(&mut ms) == 0 && (0..10000).contains(&(ms - 210866760000000 - SEED)), "SQLite UTC")?;
    let mut days = 0.0;
    require(unsafe { ((*vfs).xCurrentTime.unwrap())(vfs, &mut days) } == 0 &&
            (days - ms as f64 / 86400000.0).abs() < 0.0001, "SQLite Julian days")?;
    use tor_rtcompat::{NetStreamProvider, UdpProvider};
    let address = std::net::SocketAddr::from(([127,0,0,1],1));
    rt.block_on(async {
        require(NetStreamProvider::connect(&rt, &address, &Default::default()).await.err()
                    .is_some_and(|e| e.kind()==io::ErrorKind::PermissionDenied) &&
                UdpProvider::bind(&rt, &address).await.err()
                    .is_some_and(|e| e.kind()==io::ErrorKind::PermissionDenied), "network boundary")
    })?;
    super::event(c"provider_denials", rt.denied_operations() as i64);
    let start = rt.wallclock();
    rt.block_on(async { tokio::time::sleep(Duration::from_millis(25)).await });
    require(rt.wallclock() > start, "anchored clock did not advance")?;
    let worker_clock = CLOCK.clone();
    let elapsed = rt.block_on(async {
        let (armed, armed_rx) = tokio::sync::oneshot::channel();
        let timer = tokio::spawn(async move {
            let begin = Instant::now();
            let delay = tokio::time::sleep(Duration::from_millis(80));
            armed.send(()).unwrap();
            delay.await;
            super::phase(20, 0);
            begin.elapsed()
        });
        armed_rx.await.map_err(io::Error::other)?;
        for offset in [100_000_000_000i64, -100_000_000_000, 0] {
            worker_clock.update(SEED + offset, Source::Manual, false)?;
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        timer.await.map_err(io::Error::other)
    })?;
    require(elapsed >= Duration::from_millis(70) &&
            elapsed < Duration::from_secs(2) && stale.publish().is_err(), "clock or deadline")?;
    let before = unsafe { platform_entropy_calls() };
    std::thread::scope(|s| {
        let fill = || { let mut buf = [0; 31]; for _ in 0..16 { unsafe { platform_entropy_fill(buf.as_mut_ptr(), buf.len()) }; } };
        let other = s.spawn(fill);
        fill();
        other.join().unwrap();
    });
    require(unsafe { platform_entropy_calls() } >= before + 32, "concurrent entropy")?;
    let reads = rt.platform_validity_reads();
    let best = rt.wallclock();
    CLOCK.revoke()?;
    require(rt.wallclock() >= best && rt.platform_validity_check(valid).is_err() &&
            rt.platform_validity_reads() == reads && time(&mut ms) == sql::SQLITE_IOERR, "trust loss")?;
    super::event(c"clock_concurrency_checks", 1);
    super::event(c"monotonic_us", elapsed.as_micros() as i64);
    Ok(())
}
