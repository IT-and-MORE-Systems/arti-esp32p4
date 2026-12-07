//! COM8 test-only entry point. The caller, retirement handle and socket pool are real.
use super::*;
use futures::{AsyncReadExt, AsyncWriteExt};
use std::io;
use std::sync::{Mutex, atomic::{AtomicUsize, Ordering}, mpsc};
use std::thread;

unsafe extern "C" {
    fn esp_timer_get_time() -> i64;
    #[cfg(feature = "linger")] fn sg58_close(fd: i32) -> i32;
    #[cfg(feature = "linger")] fn sg58_waiting() -> i32;
}
fn micros() -> i64 { unsafe { esp_timer_get_time() } }

#[unsafe(no_mangle)]
pub unsafe extern "C" fn network_stress(record: *const u8, ms: i64) -> i32 {
    let record = unsafe { *record.cast::<[u8; 58]>() };
    run(record, ms).err().unwrap_or(0)
}

// A distinct provider counter measures the diagnostic owner independently
// of the preconnected progress stream. Both use the same production adapter.
#[derive(Default)]
struct Exchange {
    start: i64,
    submitted: i64,
    flushed: i64,
    end: i64,
    status: i64, // 0 success, 1 timeout, 2 I/O error, 3 incorrect reply, 4 skipped
}

async fn exchange(stream: &mut stream::Stream, byte: u8, budget: Duration) -> Exchange {
    let mut trace = Exchange { start: micros(), ..Default::default() };
    let result = tokio::time::timeout(budget, async {
        stream.write_all(&[byte]).await?;
        trace.submitted = micros();
        stream.flush().await?;
        trace.flushed = micros();
        let mut reply = [0];
        stream.read_exact(&mut reply).await?;
        Ok::<_, io::Error>(reply[0] == byte)
    }).await;
    trace.end = micros();
    trace.status = match result {
        Err(_) => 1,
        Ok(Err(_)) => 2,
        Ok(Ok(false)) => 3,
        Ok(Ok(true)) if trace.end - trace.start <= budget.as_micros() as i64 => 0,
        Ok(Ok(true)) => 1,
    };
    trace
}

fn drain(provider: &stream::Provider) -> bool {
    let deadline = Instant::now() + Duration::from_secs(10);
    while provider.active() > 0 && Instant::now() < deadline {
        thread::sleep(Duration::from_millis(5));
    }
    provider.active() == 0
}

fn run(record: [u8; 58], ms: i64) -> Result<(), i32> {
    let addr = SocketAddr::from((<[u8; 4]>::try_from(&record[..4]).unwrap(),
                                u16::from_be_bytes([record[4], record[5]])));
    let progress = stream::Provider::new(addr);
    let rt = tokio::runtime::Builder::new_current_thread().enable_time().build().map_err(|_| 62)?;
    event(c"stress_setup_start", micros());
    let connected = rt.block_on(async {
        tokio::time::timeout(Duration::from_secs(10), progress.connect(&addr, &())).await
    });
    event(c"stress_setup_end", micros());
    let (mut probe, setup_rc) = match connected {
        Ok(Ok(stream)) => (Some(stream), 0),
        Err(_) => (None, 1),
        Ok(Err(_)) => (None, 2),
    };
    event(c"stress_setup_rc", setup_rc);
    let Some(mut probe) = probe.take() else {
        return Err(if drain(&progress) { 66 } else { 65 });
    };
    let warmup = rt.block_on(exchange(&mut probe, b'P', Duration::from_secs(4)));
    event(c"stress_ready_rc", warmup.status);
    event(c"stress_ready_at", warmup.end);
    if warmup.status != 0 {
        drop(probe);
        return Err(if drain(&progress) { 66 } else { 65 });
    }
    let peer = stream::Provider::new(addr);
    let mut held = peer.clone();
    let token = cancel::Cancellation::default();
    let control = token.clone();
    let beats = Arc::new(AtomicUsize::new(0));
    let (entered, pending) = mpsc::channel();
    let (release, blocker) = mpsc::channel::<()>();
    let blocker = Mutex::new(blocker);
    held.stress = Some(Arc::new(move |socket| {
        entered.send(()).map_err(|_| io::ErrorKind::Interrupted)?;
        #[cfg(feature = "held")]
        {
            blocker.lock().unwrap().recv_timeout(Duration::from_secs(5)).ok();
            drop(socket);
        }
        #[cfg(feature = "linger")]
        {
            use std::os::fd::IntoRawFd;
            let _ = &blocker;
            if unsafe { sg58_close(socket.into_raw_fd()) } != 0 {
                return Err(io::ErrorKind::Other.into());
            }
        }
        Err(io::ErrorKind::Interrupted.into())
    }));
    let controller = thread::Builder::new().name("cancel-lab".into()).stack_size(8192)
        .spawn(move || -> Result<(i64, i64, i64, bool), i32> {
            pending.recv_timeout(Duration::from_secs(12)).map_err(|_| 62)?;
            #[cfg(feature = "linger")]
            {
                let deadline = Instant::now() + Duration::from_secs(4);
                while unsafe { sg58_waiting() } == 0 {
                    if Instant::now() >= deadline { return Err(63); }
                    thread::sleep(Duration::from_millis(2));
                }
            }
            let due = micros() + 25_000;
            thread::sleep(Duration::from_micros((due - micros()).max(0) as u64));
            let call = micros();
            let won = control.cancel();
            #[cfg(feature = "held")]
            thread::sleep(Duration::from_millis(850));
            let released = micros();
            drop(release);
            Ok((due, call, released, won))
        });
    let Ok(controller) = controller else {
        drop(probe);
        return Err(if drain(&progress) { 62 } else { 65 });
    };
    OUTER_FIXTURE.set(Some(OuterFixture { provider: held, token: token.clone(), beats: beats.clone() }));
    let mut owner = std::ptr::null_mut();
    let rc = unsafe { network_diagnostic(record.as_ptr(), ms, 0, &mut owner) };
    let returned = micros();
    let charged = peer.active();
    let before = beats.load(Ordering::Acquire);
    let short = unsafe { network_retire(&mut owner, 55) };
    let occupied = !owner.is_null();
    let after = beats.load(Ordering::Acquire);
    let mut other = std::ptr::null_mut();
    // If retirement happened early, avoid admitting a test operation on the freed pool.
    let denied = occupied && unsafe { network_diagnostic(record.as_ptr(), ms, 2, &mut other) } == 34;
    if !other.is_null() { unsafe { network_retire(&mut other, 2000) }; }
    let io = if denied && peer.active() == 1 {
        rt.block_on(exchange(&mut probe, b'M', Duration::from_millis(450)))
    } else {
        Exchange { status: 4, ..Default::default() }
    };
    let still_charged = peer.active();
    drop(probe);
    let times = controller.join();
    let retire_start = micros();
    let final_rc = unsafe { network_retire(&mut owner, 5000) };
    let ack = micros();
    let progress_done = drain(&progress);
    if !owner.is_null() || !other.is_null() || !progress_done {
        // One-shot diagnostic retains all native owners and the network until reset.
        event(c"stress_quarantine", micros());
        return Err(65);
    }
    for (name, value) in [(c"stress_io_start", io.start), (c"stress_submitted", io.submitted),
        (c"stress_flushed", io.flushed), (c"stress_io_end", io.end), (c"stress_io_rc", io.status),
        (c"stress_io_charged", still_charged as i64), (c"stress_retire_start", retire_start)] {
        event(name, value);
    }
    let (due, call, release, won) = times.map_err(|_| 62)??;
    #[cfg(feature = "linger")]
    let release = { let _ = release; unsafe extern "C" { fn sg58_exit_us() -> i64; }
        unsafe { sg58_exit_us() } };
    for (name, value) in [(c"stress_due", due), (c"stress_call", call), (c"stress_return", returned),
        (c"stress_release", release), (c"stress_ack", ack), (c"stress_charged", charged as i64),
        (c"stress_short", short.into()), (c"stress_denied", denied.into()), (c"stress_beats", (after-before) as i64),
        (c"stress_io", if io.status == 0 { io.end } else { 0 })] { event(name, value); }
    if rc == 33 && won && !token.publish() && (0..=500_000).contains(&(returned-due)) &&
        (0..=500_000).contains(&(returned-call)) && charged == 1 && short == 34 && occupied &&
        denied && after > before && io.status == 0 && still_charged == 1 && io.end < release && release-call >= 750_000 &&
        final_rc == 0 && peer.active() == 0 { Ok(()) } else { Err(64) }
}
