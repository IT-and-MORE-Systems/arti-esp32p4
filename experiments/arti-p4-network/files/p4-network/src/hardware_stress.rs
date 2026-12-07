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

fn run(record: [u8; 58], ms: i64) -> Result<(), i32> {
    let addr = SocketAddr::from((<[u8; 4]>::try_from(&record[..4]).unwrap(),
                                u16::from_be_bytes([record[4], record[5]])));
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
        }).map_err(|_| 62)?;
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
    let progressed = if denied {
        tokio::runtime::Builder::new_current_thread().enable_time().build().ok().and_then(|rt|
            rt.block_on(async { tokio::time::timeout(Duration::from_millis(450), async {
                let mut stream = peer.connect(&addr, &()).await?;
                stream.write_all(b"x").await?;
                stream.flush().await?;
                let mut reply = [0];
                stream.read_exact(&mut reply).await?;
                Ok::<_, io::Error>(reply == *b"x")
            }).await.ok()?.ok() })).unwrap_or(false)
    } else { false };
    let progress_us = micros();
    let times = controller.join();
    // Keep ownership through a short wait or late close. The board watchdog bounds quarantine.
    let mut final_rc = unsafe { network_retire(&mut owner, 5000) };
    while !owner.is_null() && final_rc == 34 { final_rc = unsafe { network_retire(&mut owner, 5000) }; }
    if !owner.is_null() { loop { thread::sleep(Duration::from_secs(1)); } }
    let ack = micros();
    let (due, call, release, won) = times.map_err(|_| 62)??;
    #[cfg(feature = "linger")]
    let release = { let _ = release; unsafe extern "C" { fn sg58_exit_us() -> i64; }
        unsafe { sg58_exit_us() } };
    for (name, value) in [(c"stress_due", due), (c"stress_call", call), (c"stress_return", returned),
        (c"stress_release", release), (c"stress_ack", ack), (c"stress_charged", charged as i64),
        (c"stress_short", short.into()), (c"stress_denied", denied.into()), (c"stress_beats", (after-before) as i64),
        (c"stress_io", if progressed { progress_us } else { 0 })] { event(name, value); }
    if rc == 33 && won && !token.publish() && (0..=500_000).contains(&(returned-due)) &&
        (0..=500_000).contains(&(returned-call)) && charged == 1 && short == 34 && occupied &&
        denied && after > before && progressed && progress_us < release && release-call >= 750_000 &&
        final_rc == 0 && peer.active() == 0 { Ok(()) } else { Err(64) }
}
