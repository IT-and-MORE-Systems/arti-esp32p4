//! Offline control for the same exported ABI and preconnected progress stream.
#![cfg(all(feature = "held", not(target_os = "espidf")))]
extern crate p4_network;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::sync::OnceLock;
use std::thread;
use std::time::{Duration, Instant};

#[unsafe(no_mangle)]
extern "C" fn esp_timer_get_time() -> i64 {
    static ORIGIN: OnceLock<Instant> = OnceLock::new();
    ORIGIN.get_or_init(Instant::now).elapsed().as_micros() as i64 + 1
}
unsafe extern "C" {
    fn network_stress(record: *const u8, ms: i64) -> i32;
}

fn case(admission_delay: u64, reply_delay: u64) -> i32 {
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let mut record = [0u8; 58];
    record[..4].copy_from_slice(&[127, 0, 0, 1]);
    record[4..6].copy_from_slice(&listener.local_addr().unwrap().port().to_be_bytes());
    listener.set_nonblocking(true).unwrap();
    let peer = thread::spawn(move || {
        let until = Instant::now() + Duration::from_secs(8);
        let accept = || loop {
            match listener.accept() {
                Ok((s, _)) => {
                    s.set_nonblocking(false).unwrap();
                    s.set_read_timeout(Some(Duration::from_secs(3))).unwrap();
                    s.set_write_timeout(Some(Duration::from_secs(3))).unwrap();
                    break s;
                }
                Err(e) if e.kind() == std::io::ErrorKind::WouldBlock && Instant::now() < until =>
                    thread::sleep(Duration::from_millis(2)),
                Err(e) => panic!("loopback accept: {e}"),
            }
        };
        let mut progress = accept();
        let mut byte = [0];
        progress.read_exact(&mut byte).unwrap();
        assert_eq!(byte, *b"P");
        thread::sleep(Duration::from_millis(admission_delay));
        progress.write_all(&byte).unwrap();
        let _owned = accept();
        progress.read_exact(&mut byte).unwrap();
        assert_eq!(byte, *b"M");
        thread::sleep(Duration::from_millis(reply_delay));
        let _ = progress.write_all(&byte); // The late-reply case may already have retired.
    });
    let rc = unsafe { network_stress(record.as_ptr(), 1_800_000_000_000) };
    peer.join().unwrap();
    rc
}

#[test]
fn setup_delay_is_separate_and_measured_echo_has_its_own_deadline() {
    assert_eq!(case(600, 80), 0);
    assert_eq!(case(0, 620), 64);
    assert_eq!(case(0, 0), 0); // Reacquire after a failed exchange.
}
