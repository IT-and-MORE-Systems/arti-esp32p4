use super::*;
use futures::AsyncWriteExt;
use std::io::Read;
use std::net::TcpListener;
use std::sync::{Mutex, atomic::{AtomicUsize, Ordering}, mpsc};
use std::thread;

#[test]
fn outer_cancellation_with_live_worker() {
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let addr = listener.local_addr().unwrap();
    let peer = stream::Provider::new(addr);
    let mut held = peer.clone();
    let token = cancel::Cancellation::default();
    let beats = Arc::new(AtomicUsize::new(0));
    let (entered, pending) = mpsc::sync_channel(1);
    let (release, blocker) = mpsc::channel::<()>();
    let blocker = Mutex::new(blocker);
    held.connect_barrier = Some(Arc::new(move || {
        entered.send(()).unwrap();
        // Sender drop also releases this worker if the control thread unwinds.
        let _ = blocker.lock().unwrap().recv_timeout(Duration::from_secs(5));
    }));
    OUTER_FIXTURE.set(Some(OuterFixture {
        provider: held, token: token.clone(), beats: beats.clone(),
    }));
    let control = token.clone();
    let (times, cancelled) = mpsc::channel();
    let controller = thread::spawn(move || {
        pending.recv_timeout(Duration::from_secs(5)).unwrap();
        let due = Instant::now() + Duration::from_millis(25);
        thread::sleep(due.saturating_duration_since(Instant::now()));
        let call = Instant::now();
        assert!(control.cancel());
        times.send((due, call)).unwrap();
        thread::sleep(Duration::from_millis(850));
        let released = Instant::now();
        drop(release);
        released
    });

    let mut record = [0; 58];
    record[..4].copy_from_slice(&[127, 0, 0, 1]);
    record[4..6].copy_from_slice(&addr.port().to_be_bytes());
    let mut retirement = std::ptr::null_mut();
    let epoch_ms = 1_800_000_000_000;
    let rc = unsafe { network_diagnostic(record.as_ptr(), epoch_ms, 0, &mut retirement) };
    let returned = Instant::now();
    let (due, call) = cancelled.recv_timeout(Duration::from_secs(2)).unwrap();
    println!("outer rc={rc} scheduled_to_caller={:?} call_to_caller={:?} live={}",
        returned - due, returned - call, peer.active());
    assert_eq!(rc, 33);
    assert!(returned - due < Duration::from_millis(500) && returned - call < Duration::from_millis(500),
            "outer cancellation exceeded 500 ms");
    assert!(!token.publish());
    assert_eq!(peer.active(), 1);
    let before = beats.load(Ordering::Acquire);
    assert_eq!(unsafe { network_retire(&mut retirement, 55) }, 34);
    assert!(!retirement.is_null());
    assert_eq!(unsafe { network_diagnostic(record.as_ptr(), epoch_ms, 0, &mut retirement) }, 34);
    let mut other_owner = std::ptr::null_mut();
    assert_eq!(unsafe { network_diagnostic(record.as_ptr(), epoch_ms, 2, &mut other_owner) }, 34);
    assert!(other_owner.is_null());
    let after = beats.load(Ordering::Acquire);
    assert!(after > before);
    let begin = Instant::now();
    let rt = tokio::runtime::Builder::new_current_thread().enable_time().build().unwrap();
    rt.block_on(async {
        tokio::time::timeout(Duration::from_millis(400), async {
            let mut socket = peer.connect(&addr, &()).await.unwrap();
            socket.write_all(b"x").await.unwrap();
            socket.flush().await.unwrap();
        }).await.unwrap();
    });
    let (mut socket, _) = listener.accept().unwrap();
    socket.set_read_timeout(Some(Duration::from_millis(300))).unwrap();
    let mut byte = [0];
    socket.read_exact(&mut byte).unwrap();
    assert_eq!(byte, *b"x");
    let other_done = Instant::now();
    let released = controller.join().unwrap();
    assert!(other_done < released && released - call >= Duration::from_millis(750));
    assert_eq!(unsafe { network_retire(&mut retirement, 2000) }, 0);
    assert!(retirement.is_null());
    assert_eq!(peer.active(), 0);
    let drained = released.elapsed();
    assert_eq!(unsafe { network_diagnostic(record.as_ptr(), epoch_ms, 2, &mut other_owner) }, 0);
    assert_eq!(unsafe { network_retire(&mut other_owner, 2000) }, 0);
    println!("worker_hold={:?} heartbeat_ticks={} unrelated_io={:?} retirement_after_release={:?} live=0",
        released - call, after - before, other_done - begin, drained);
}
