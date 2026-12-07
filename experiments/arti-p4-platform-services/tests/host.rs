use std::ffi::CStr;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant, UNIX_EPOCH};
use tor_rtcompat::{ToplevelBlockOn, tokio::{OfflineRuntime, PlatformTime, Source, Validity}};
use rand08::RngCore;
use rand10::Rng;

#[path="../src/platform.rs"]
mod platform;

fn event(name: &CStr, value: i64) { println!("{} {value}", name.to_str().unwrap()); }
fn phase(_: u32, _: u32) {}
static ENABLED: AtomicBool = AtomicBool::new(false);
static FAULT: AtomicBool = AtomicBool::new(false);
static COUNT: AtomicU32 = AtomicU32::new(0);
#[link(name="platform_entropy", kind="static")]
unsafe extern "C" {
    fn platform_entropy_fill(out: *mut u8, len: usize);
    fn platform_entropy_init();
}

#[unsafe(no_mangle)]
extern "C" fn platform_source_enable() { assert!(!ENABLED.swap(true, Ordering::SeqCst)); }
#[unsafe(no_mangle)]
unsafe extern "C" fn platform_source_read(p: *mut u8, n: usize) -> bool {
    assert!(ENABLED.load(Ordering::SeqCst));
    let offset = COUNT.fetch_add(n as u32, Ordering::SeqCst);
    for i in 0..n { unsafe { p.add(i).write(if FAULT.load(Ordering::Relaxed) { 0 } else { ((offset + i as u32) % 251) as u8 }) }; }
    true
}
#[unsafe(no_mangle)]
extern "C" fn platform_source_fatal() -> ! { println!("DETECTED_FATAL"); std::process::exit(48); }
#[unsafe(no_mangle)]
unsafe extern "C" fn esp_fill_random(p: *mut u8, n: usize) -> u32 {
    unsafe { platform_entropy_fill(p,n); }
    0
}

fn clock_cases() {
    let owner = Arc::new(PlatformTime::cold(false));
    assert!(owner.snapshot().utc.is_none());
    for src in [Source::Manual, Source::Rtc, Source::Network, Source::TorVerified] {
        owner.update(2_147_483_648_000, src, true).unwrap();
        assert_eq!(owner.snapshot().validity, Validity::Plausible);
        assert!(OfflineRuntime::create_platform(owner.clone()).is_err());
    }
    let clock = Arc::new(PlatformTime::cold(true));
    assert!(clock.update(i64::MAX, Source::Manual, false).is_err());
    assert!(clock.update(-1, Source::Manual, false).is_err());
    clock.update(2_147_483_647_999, Source::Manual, false).unwrap();
    clock.update(2_147_483_648_001, Source::Rtc, true).unwrap();
    assert_eq!(clock.snapshot().validity, Validity::Trusted);
    let rt = OfflineRuntime::create_platform(clock.clone()).unwrap();
    let interval = UNIX_EPOCH..(UNIX_EPOCH + Duration::from_secs(3_000_000_000));
    let op = rt.platform_validity_check(interval.clone()).unwrap();
    clock.revoke().unwrap();
    assert!(op.publish().is_err() && rt.platform_validity_check(interval).is_err());
    rt.block_on(async {
        let start = Instant::now();
        let (cancel, waiter) = tokio::sync::oneshot::channel();
        let mut beat = tokio::time::interval(Duration::from_millis(5));
        let updates = clock.clone();
        let updater = tokio::spawn(async move {
            for i in 0..6 {
                updates.update(if i%2==0 { 10_000 } else { 2_500_000_000_000 }, Source::Manual, false).unwrap();
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
            cancel.send(()).unwrap();
        });
        tokio::time::timeout(Duration::from_secs(2), async {
            for _ in 0..5 { beat.tick().await; }
            waiter.await.unwrap();
            updater.await.unwrap();
        }).await.unwrap();
        assert!(start.elapsed() >= Duration::from_millis(20));
    });
    let count = Arc::new(std::sync::Barrier::new(2));
    std::thread::scope(|s| {
        let b = count.clone();
        let c = clock.clone();
        s.spawn(move || {
            b.wait();
            for _ in 0..2000 {
                c.update(2_500_000_000_000, Source::Network, false).unwrap();
                c.update(10_000, Source::Manual, false).unwrap();
            }
        });
        count.wait();
        for _ in 0..2000 {
            let snap = clock.snapshot();
            let sec = snap.utc.unwrap().duration_since(UNIX_EPOCH).unwrap().as_secs();
            if snap.source == Source::Network {
                assert_eq!(snap.validity, Validity::Plausible);
                assert!((2_500_000_000..2_500_000_002).contains(&sec));
            } else { assert_eq!(snap.validity, Validity::Trusted); }
        }
    });
    clock.update(253_402_300_799_999, Source::Manual, false).unwrap();
    std::thread::sleep(Duration::from_millis(2));
    assert_eq!(clock.snapshot().validity, Validity::Unset);
}

fn main() {
    unsafe { platform_entropy_init() };
    let mode = std::env::args().nth(1).unwrap();
    if mode == "positive" {
        platform::exercise().unwrap();
        clock_cases();
    } else {
        let mut buf = [0; 32];
        let mut a = rand08::thread_rng();
        let mut b = rand10::rng();
        a.fill_bytes(&mut buf);
        b.fill_bytes(&mut buf);
        println!("CACHES_PRIMED");
        FAULT.store(true, Ordering::SeqCst);
        match mode.as_str() {
            "cached02" => getrandom02::getrandom(&mut buf).unwrap(),
            "cached04" => getrandom04::fill(&mut buf).unwrap(),
            "sqlite" => unsafe {
                let v = libsqlite3_sys::sqlite3_vfs_find(std::ptr::null());
                ((*v).xRandomness.unwrap())(v, 32, buf.as_mut_ptr().cast());
            },
            _ => panic!("unknown case"),
        }
        a.fill_bytes(&mut buf);
        b.fill_bytes(&mut buf);
    }
    println!("NORMAL_SUCCESS");
}
