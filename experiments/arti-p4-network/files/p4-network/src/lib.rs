pub mod stream;
pub mod cancel;
#[cfg(feature = "channel")]
mod channel;

#[cfg(target_os = "espidf")]
#[path = "../../p4-runtime-probe/src/allocator.rs"]
mod allocator;
#[cfg(target_os = "espidf")]
#[global_allocator]
static HEAP: allocator::CapabilityHeap = allocator::CapabilityHeap;

use std::{net::SocketAddr, sync::Arc, time::{Duration, Instant, SystemTime}};
use tor_rtcompat::{NetStreamProvider, ToplevelBlockOn, tokio::{OfflineRuntime, PlatformTime, Source, Validity}};

#[cfg(target_os = "espidf")]
unsafe extern "C" {
    fn network_epoch() -> u32;
    fn lab_event(event: *const std::ffi::c_char, value: i64);
}
fn event(name: &std::ffi::CStr, value: i64) {
    #[cfg(target_os = "espidf")]
    unsafe { lab_event(name.as_ptr(), value) }
    #[cfg(not(target_os = "espidf"))]
    let _ = (name, value);
}

fn epoch() -> u32 {
    #[cfg(target_os = "espidf")]
    return unsafe { network_epoch() };
    #[cfg(not(target_os = "espidf"))]
    return 1;
}

#[derive(Clone)]
struct Admission {
    clock: Arc<PlatformTime>,
    clock_generation: u64,
    epoch: u32,
    #[cfg(test)]
    simulated_station: Option<Arc<std::sync::atomic::AtomicU32>>,
    token: cancel::Cancellation,
}
impl Admission {
    fn capture(clock: Arc<PlatformTime>) -> Result<Self, i32> {
        let clock_generation = clock.snapshot().generation;
        let result = Self { clock, clock_generation, epoch: epoch(), #[cfg(test)] simulated_station: None, token: Default::default() };
        result.now()?;
        Ok(result)
    }
    fn now(&self) -> Result<SystemTime, i32> {
        let s = self.clock.snapshot();
        let station = epoch();
        #[cfg(test)]
        let station = self.simulated_station.as_ref().map_or(station, |e| e.load(std::sync::atomic::Ordering::Acquire));
        if self.token.is_cancelled() || self.epoch & 1 == 0 || self.epoch != station || s.validity != Validity::Trusted || s.generation != self.clock_generation { return Err(30); }
        s.utc.ok_or(30)
    }
    async fn run<F>(&self, attempt: F) -> Result<(), i32>
    where F: std::future::Future<Output = Result<(), i32>> {
        let invalidated = async {
            loop {
                tokio::time::sleep(Duration::from_millis(20)).await;
                self.now()?;
            }
            #[allow(unreachable_code)] Ok::<(), i32>(())
        };
        tokio::select! {
            biased;
            _ = self.token.cancelled() => Err(33),
            err = invalidated => { self.token.cancel(); err },
            _ = tokio::time::sleep(Duration::from_secs(30)) => { self.token.cancel(); Err(33) },
            result = attempt => result,
        }
    }
    fn publish(&self, expiry: SystemTime) -> Result<(), i32> {
        if self.now()? > expiry || !self.token.publish() || self.now()? > expiry { return Err(43); }
        Ok(())
    }

}

// The board has one station owner. Independent sockets can use the live provider;
// starting a new diagnostic must not create another pool during its retirement.
static DIAGNOSTIC_OWNED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Opaque, single-owner board handle. Only a retirement acknowledgement releases it.
pub struct Retirement {
    done: std::sync::mpsc::Receiver<i32>,
    task: std::thread::JoinHandle<()>,
}

#[cfg(any(test, feature = "held", feature = "linger"))]
#[derive(Clone)]
struct OuterFixture {
    provider: stream::Provider,
    token: cancel::Cancellation,
    beats: Arc<std::sync::atomic::AtomicUsize>,
}
#[cfg(any(test, feature = "held", feature = "linger"))]
std::thread_local! {
    static OUTER_FIXTURE: std::cell::RefCell<Option<OuterFixture>> = const { std::cell::RefCell::new(None) };
}

/// Return the logical status once. The caller must acknowledge retirement separately.
///
/// # Safety
/// Supply a readable 58-byte record and an exclusively owned, initially null handle.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn network_diagnostic(record: *const u8, ms: i64, mode: u32,
    retirement: &mut *mut Retirement) -> i32 {
    use std::sync::atomic::Ordering;
    if !retirement.is_null() || DIAGNOSTIC_OWNED.compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire).is_err() {
        return 34;
    }
    let record = unsafe { *record.cast::<[u8; 58]>() };
    let (result_tx, result_rx) = std::sync::mpsc::channel();
    let (done_tx, done_rx) = std::sync::mpsc::channel();
    let builder = std::thread::Builder::new().name("network-diag".into());
    #[cfg(target_os = "espidf")]
    let builder = builder.stack_size(64 * 1024);
    #[cfg(any(test, feature = "held", feature = "linger"))]
    let fixture = OUTER_FIXTURE.take();
    let task = builder.spawn(move || {
        let mut completion = Some(result_tx);
        let rc = diagnostic(&record, ms, mode, &mut completion, #[cfg(any(test, feature = "held", feature = "linger"))] fixture).err().unwrap_or(0);
        // Pre-admission errors and the cold-clock case never enter the run loop.
        let physical = if let Some(result) = completion.take() {
            let _ = result.send(rc);
            0
        } else { rc };
        #[cfg(target_os = "espidf")]
        { unsafe extern "C" { fn lab_phase(phase: u32, cycle: u32); }
          unsafe { lab_phase(5, 0) }; }
        let _ = done_tx.send(physical);
    });
    let Ok(task) = task else {
        DIAGNOSTIC_OWNED.store(false, std::sync::atomic::Ordering::Release);
        return 47;
    };
    *retirement = Box::into_raw(Box::new(Retirement { done: done_rx, task }));
    result_rx.recv().unwrap_or(47)
}

/// Wait for physical retirement. A timeout preserves the handle for a later wait.
///
/// # Safety
/// Pass the same exclusively owned handle supplied to network_diagnostic.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn network_retire(retirement: &mut *mut Retirement, timeout_ms: u32) -> i32 {
    let Some(owner) = (unsafe { retirement.as_ref() }) else { return 0 };
    match owner.done.recv_timeout(Duration::from_millis(timeout_ms.into())) {
        Err(std::sync::mpsc::RecvTimeoutError::Timeout) => 34,
        Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => 47,
        Ok(physical) => {
            let owner = unsafe { Box::from_raw(std::mem::replace(retirement, std::ptr::null_mut())) };
            if owner.task.join().is_err() { return 47; }
            DIAGNOSTIC_OWNED.store(false, std::sync::atomic::Ordering::Release);
            physical
        }
    }
}

#[inline(never)]
fn diagnostic(record: &[u8; 58], ms: i64, mode: u32,
    completion: &mut Option<std::sync::mpsc::Sender<i32>>,
    #[cfg(any(test, feature = "held", feature = "linger"))] fixture: Option<OuterFixture>) -> Result<(), i32> {
    let clock = Arc::new(PlatformTime::cold(true));
    if mode == 3 && !cfg!(feature = "fault") { return Err(46); }
    if mode != 2 { clock.update(ms, Source::Manual, false).map_err(|_| 30)?; }
    let gate = match Admission::capture(clock.clone()) {
        Err(30) if mode == 2 => { event(c"cold_denied", 1); return Ok(()); }
        result => result?,
    };
    let rt = OfflineRuntime::create_platform(clock).map_err(|_| 31)?;
    let ip: [u8; 4] = record[..4].try_into().unwrap();
    let endpoint = SocketAddr::from((ip, u16::from_be_bytes(record[4..6].try_into().unwrap())));
    let provider = stream::Provider::new(endpoint);
    #[cfg(any(test, feature = "held", feature = "linger"))]
    let (provider, gate, beats) = match fixture {
        Some(f) => (f.provider, Admission { token: f.token, ..gate }, Some(f.beats)),
        None => (provider, gate, None),
    };
    rt.block_on(async {
        let (stop, mut stopped) = tokio::sync::oneshot::channel::<()>();
        let heartbeat = tokio::spawn(async move {
            let mut last = Instant::now();
            let mut max = Duration::ZERO;
            loop {
                tokio::select! {
                    _ = &mut stopped => break,
                    _ = tokio::time::sleep(Duration::from_millis(10)) => {
                        #[cfg(any(test, feature = "held", feature = "linger"))]
                        if let Some(count) = &beats { count.fetch_add(1, std::sync::atomic::Ordering::Release); }
                        let now = Instant::now();
                        max = max.max(now - last);
                        last = now;
                    }
                }
            }
            max.max(last.elapsed())
        });
        let attempt = async {
            gate.now()?;
            let start = Instant::now();
            let stream = provider.connect(&endpoint, &()).await.map_err(|_| 32)?;
            gate.now()?;
            event(c"tcp_us", start.elapsed().as_micros() as i64);
            #[cfg(feature = "channel")]
            return channel::authenticate(stream, endpoint, record, &gate, &rt, mode).await;
            #[cfg(not(feature = "channel"))]
            { drop(stream); Ok(()) }
        };
        let outcome = gate.run(attempt).await;
        let outcome = outcome.and_then(|()| {
            gate.now()?;
            if !gate.token.finish_success() { return Err(30); }
            gate.now().map(|_| ())
        });
        let result = completion.take().expect("single diagnostic completion");
        let _ = result.send(outcome.err().unwrap_or(0));
        let retire = Instant::now();
        while provider.active() > 0 {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        let _ = stop.send(());
        let (rx, tx) = provider.queue_peaks();
        event(c"rx_peak_bytes", rx as i64);
        event(c"tx_peak_bytes", tx as i64);
        event(c"heartbeat_max_us", heartbeat.await.map_err(|_| 48)?.as_micros() as i64);
        event(c"retire_us", retire.elapsed().as_micros() as i64);
        event(c"owned_workers", provider.active() as i64);
        Ok(())
    })
}


#[cfg(all(test, feature = "channel"))]
mod tests {
    use super::*;
    use tor_rtcompat::{TlsProvider, tls::{RustlsProvider, TlsConnector}};
    use std::{net::TcpListener, thread};

    #[tokio::test]
    async fn natural_expiry_and_stale_generation() {
        let clock = Arc::new(PlatformTime::cold(true));
        assert!(Admission::capture(clock.clone()).is_err());
        clock.update(1_800_000_000_000, Source::Manual, false).unwrap();
        let gate = Admission::capture(clock.clone()).unwrap();
        let expiry = gate.now().unwrap() + Duration::from_millis(10);
        tokio::time::sleep(Duration::from_millis(25)).await;
        assert!(gate.publish(expiry).is_err());
        assert_eq!(clock.snapshot().generation, gate.clock_generation);
        clock.update(1_800_000_020_000, Source::Manual, false).unwrap();
        assert!(gate.now().is_err());
    }

    #[test]
    fn revoke_during_real_link_handshake() {
        let path = std::path::PathBuf::from(std::env::var_os("SG52_FIXTURE").unwrap());
        let record: [u8;58] = std::fs::read(path.join("stalled-link.bin")).unwrap().try_into().unwrap();
        let endpoint = SocketAddr::from((<[u8;4]>::try_from(&record[..4]).unwrap(), u16::from_be_bytes(record[4..6].try_into().unwrap())));
        let clock = Arc::new(PlatformTime::cold(true));
        clock.update(1_800_000_000_000, Source::Manual, false).unwrap();
        let gate = Admission::capture(clock.clone()).unwrap();
        let rt = OfflineRuntime::create_platform(clock.clone()).unwrap();
        let revoker = thread::spawn(move || {
            let start = Instant::now();
            while !path.join("stalled-link.ready").exists() {
                assert!(start.elapsed() < Duration::from_secs(8));
                thread::sleep(Duration::from_millis(2));
            }
            let due = Instant::now() + Duration::from_millis(10);
            thread::sleep(due.saturating_duration_since(Instant::now()));
            let call = Instant::now();
            clock.revoke().unwrap();
            (due, call)
        });
        let provider = stream::Provider::new(endpoint);
        let rc = rt.block_on(gate.run(async {
            let stream = provider.connect(&endpoint, &()).await.map_err(|_| 32)?;
            channel::authenticate(stream, endpoint, &record, &gate, &rt, 0).await
        }));
        let terminal = Instant::now();
        let (due, call) = revoker.join().unwrap();
        assert_eq!(rc, Err(30));
        println!("stalled link due-to-result={:?} call-to-result={:?}",terminal-due,terminal-call);
        assert!(terminal-due < Duration::from_millis(500));
    }

    #[test]
    fn fresh_channel_after_simulated_station_loss() {
        use std::sync::atomic::{AtomicU32, Ordering};
        let path = std::path::PathBuf::from(std::env::var_os("SG52_FIXTURE").unwrap());
        let record: [u8; 58] = std::fs::read(path.join("reconnect.bin")).unwrap().try_into().unwrap();
        let endpoint = SocketAddr::from((<[u8;4]>::try_from(&record[..4]).unwrap(),
                                         u16::from_be_bytes(record[4..6].try_into().unwrap())));
        let clock = Arc::new(PlatformTime::cold(true));
        let ms = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH).unwrap().as_millis() as i64;
        clock.update(ms, Source::Manual, false).unwrap();
        let rt = OfflineRuntime::create_platform(clock.clone()).unwrap();
        let station = Arc::new(AtomicU32::new(1));
        let mut old = Admission::capture(clock.clone()).unwrap();
        old.simulated_station = Some(station.clone());
        let lost = station.clone();
        let drop_link = thread::spawn(move || {
            let start = Instant::now();
            while !path.join("reconnect.ready").exists() {
                assert!(start.elapsed() < Duration::from_secs(8));
                thread::sleep(Duration::from_millis(2));
            }
            lost.store(2, Ordering::Release);
        });
        let provider = stream::Provider::new(endpoint);
        rt.block_on(async {
            let authenticate = |gate: Admission| {
                let provider = provider.clone();
                let rt = rt.clone();
                async move {
                    gate.run(async {
                        let socket = provider.connect(&endpoint, &()).await.map_err(|_| 32)?;
                        channel::authenticate(socket, endpoint, &record, &gate, &rt, 0).await
                    }).await
                }
            };
            assert_eq!(authenticate(old.clone()).await, Err(30));
            drop_link.join().unwrap();
            station.store(3, Ordering::Release);
            assert!(old.now().is_err());
            let mut fresh = Admission::capture(clock).unwrap();
            fresh.epoch = 3;
            fresh.simulated_station = Some(station);
            assert_eq!(authenticate(fresh).await, Ok(()));
            tokio::time::timeout(Duration::from_secs(2), async {
                while provider.active() > 0 { tokio::time::sleep(Duration::from_millis(5)).await; }
            }).await.unwrap();
        });
    }

    #[tokio::test]
    async fn stalled_tls_revocation_and_cancel() {
        channel::init_provider().unwrap();
        for revoke in [true, false] {
            let clock = Arc::new(PlatformTime::cold(true));
            clock.update(1_800_000_000_000, Source::Manual, false).unwrap();
            let gate = Admission::capture(clock.clone()).unwrap();
            let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
            let endpoint = listener.local_addr().unwrap();
            let provider = stream::Provider::new(endpoint);
            let token = gate.token.clone();
            let server = thread::spawn(move || {
                use std::io::Read;
                let (mut peer, _) = listener.accept().unwrap();
                // Receive a real ClientHello (with generated key shares).
                let mut header = [0; 5];
                peer.read_exact(&mut header).unwrap();
                assert_eq!(header[0], 22);
                let mut msg = vec![0; usize::from(u16::from_be_bytes([header[3], header[4]]))];
                peer.read_exact(&mut msg).unwrap();
                let due = Instant::now() + Duration::from_millis(20);
                thread::sleep(due.saturating_duration_since(Instant::now()));
                let call = Instant::now();
                if revoke { clock.revoke().unwrap(); } else { assert!(token.cancel()); }
                let mut drain = Vec::new();
                let _ = peer.read_to_end(&mut drain);
                (due, call)
            });
            let io = async {
                let tcp = provider.connect(&endpoint, &()).await.map_err(|_| 32)?;
                RustlsProvider::with_time_provider(Arc::new(channel::TlsClock(gate.clone())))
                    .tls_connector().negotiate_unvalidated(tcp, "fixture.invalid").await.map_err(|_| 36)?;
                gate.publish(gate.now()? + Duration::from_secs(3))
            };
            assert_eq!(gate.run(io).await, Err(if revoke { 30 } else { 33 }));
            let terminal = Instant::now();
            let (due, call) = server.join().unwrap();
            let elapsed = terminal - due;
            println!("stalled TLS revoke={revoke} due-to-result={elapsed:?} call-to-result={:?}", terminal-call);
            assert!(elapsed < Duration::from_millis(500));
            assert!(gate.publish(SystemTime::now() + Duration::from_secs(1)).is_err());
        }
    }
}

#[cfg(test)]
mod outer_test;

#[cfg(any(feature = "held", feature = "linger"))]
mod hardware_stress;
