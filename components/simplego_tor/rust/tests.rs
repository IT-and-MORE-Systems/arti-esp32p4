//! Conformance tests of the SimpleGo Tor transport on the PC (#086 B6): one
//! test per rule of `sg_transport.h` that #086 B1 to B3 name. They drive the
//! same code the board runs (`transport.rs`, through the C ABI where the
//! rule is about arguments), with a loopback connector: a local TCP server
//! plays each case. Names and isolation are checked at the connector
//! boundary here and against live Tor in `host-smp`.
//!
//! Built as an integration test of p4-tor (tests/sgtor.rs in the lab).
//! The transport is process-global, so the tests take `SERIAL` and run one
//! at a time.
use p4_tor::sgtor::transport::{self as t, Connected, Connector, Isolation, Target};
use futures::future::BoxFuture;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::SeqCst};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

static SERIAL: Mutex<()> = Mutex::new(());

fn rt() -> &'static tokio::runtime::Runtime {
    static RT: OnceLock<tokio::runtime::Runtime> = OnceLock::new();
    RT.get_or_init(|| tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_all().build().unwrap())
}

/// How the fake connector behaves.
#[derive(Clone, Copy, PartialEq)]
enum Mode { Loopback, Hang, CancelThenSucceed }

#[derive(Default)]
struct Seen { calls: Vec<(Target, u16, u64)> }

struct Fake { addr: std::net::SocketAddr, mode: Mode, seen: Arc<Mutex<Seen>>, connected: Arc<AtomicUsize> }

impl Connector for Fake {
    fn connect(&self, target: Target, port: u16, group: u64) -> BoxFuture<'static, Result<Connected, i32>> {
        self.seen.lock().unwrap().calls.push((target, port, group));
        let (addr, mode, connected) = (self.addr, self.mode, self.connected.clone());
        Box::pin(async move {
            match mode {
                Mode::Hang => { futures::future::pending::<()>().await; unreachable!() }
                Mode::Loopback | Mode::CancelThenSucceed => {}
            }
            let s = tokio::net::TcpStream::connect(addr).await.map_err(|_| t::ERR_IO)?;
            connected.fetch_add(1, SeqCst);
            // The connect completes, and cancel_opens() arrives at the same time.
            if mode == Mode::CancelThenSucceed { t::cancel_opens(); }
            use tokio_util::compat::TokioAsyncReadCompatExt;
            Ok(Connected { stream: Box::new(s.compat()), circuit: Some(format!("Circ test.{port}")) })
        })
    }
}

/// A one-connection server thread running `play`.
struct Server { addr: std::net::SocketAddr, th: Option<std::thread::JoinHandle<()>> }
impl Server {
    fn start(play: impl FnOnce(TcpStream) + Send + 'static) -> Self {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = l.local_addr().unwrap();
        let th = std::thread::spawn(move || {
            // No case waits forever for a connection that never comes.
            l.set_nonblocking(true).unwrap();
            let end = Instant::now() + Duration::from_secs(10);
            while Instant::now() < end {
                match l.accept() {
                    Ok((c, _)) => { c.set_nonblocking(false).unwrap(); play(c); return; }
                    Err(_) => std::thread::sleep(Duration::from_millis(2)),
                }
            }
        });
        Server { addr, th: Some(th) }
    }
    fn join(mut self) { if let Some(t) = self.th.take() { let _ = t.join(); } }
}

fn setup(addr: std::net::SocketAddr, mode: Mode) -> (Arc<Mutex<Seen>>, Arc<AtomicUsize>) {
    let seen = Arc::new(Mutex::new(Seen::default()));
    let connected = Arc::new(AtomicUsize::new(0));
    t::install(rt().handle().clone(), Arc::new(Fake { addr, mode, seen: seen.clone(), connected: connected.clone() }));
    t::set_status(t::STATE_READY, 100, "ready");
    (seen, connected)
}

fn iso(n: u8) -> Isolation {
    Isolation { relay_id: [n; 32], purpose: 0, peer_slot: -1, slot_generation: 0 }
}

fn open(host: &str) -> Box<t::Stream> {
    t::open(host, 5223, &iso(1), 5000).expect("open")
}

fn read_exact(s: &t::Stream, n: usize, ms: u32) -> Vec<u8> {
    let mut out = vec![0u8; n];
    let mut got = 0;
    let end = Instant::now() + Duration::from_millis(u64::from(ms));
    while got < n && Instant::now() < end {
        let r = t::read(s, &mut out[got..], 200);
        if r > 0 { got += r as usize } else if r != t::TIMEOUT { break }
    }
    out.truncate(got);
    out
}

// ---------------------------------------------------------------------------
// B1: stream rules
// ---------------------------------------------------------------------------

/// Arguments: NULL pointers, port 0, timeouts above the maximum; close(NULL)
/// and shutdown(NULL) are no-ops; *out is NULL after a failed open.
#[test]
fn b1_arguments() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|_| {});
    setup(srv.addr, Mode::Loopback);
    let id = [7u8; 32];
    let host = c"relay.example";
    unsafe {
        assert_eq!(t::sgtor_open(host.as_ptr(), 5223, id.as_ptr(), 0, -1, 0, 1000, std::ptr::null_mut()), t::ERR_ARG);
        let mut out: *mut t::Stream = 1 as *mut _;
        assert_eq!(t::sgtor_open(std::ptr::null(), 5223, id.as_ptr(), 0, -1, 0, 1000, &mut out), t::ERR_ARG);
        assert!(out.is_null(), "*out is NULL after a failed open");
        assert_eq!(t::sgtor_open(c"".as_ptr(), 5223, id.as_ptr(), 0, -1, 0, 1000, &mut out), t::ERR_ARG);
        assert_eq!(t::sgtor_open(host.as_ptr(), 0, id.as_ptr(), 0, -1, 0, 1000, &mut out), t::ERR_ARG);
        assert_eq!(t::sgtor_open(host.as_ptr(), 5223, id.as_ptr(), 0, -1, 0, t::TIMEOUT_MAX_MS + 1, &mut out), t::ERR_ARG);
        assert!(out.is_null());
        assert_eq!(t::sgtor_read(std::ptr::null_mut(), [0u8; 1].as_mut_ptr(), 1, 0), t::ERR_ARG);
        assert_eq!(t::sgtor_write(std::ptr::null_mut(), [0u8; 1].as_ptr(), 1, 0), t::ERR_ARG);
        t::sgtor_close(std::ptr::null_mut());
        t::sgtor_shutdown(std::ptr::null_mut());
        let mut ok: *mut t::Stream = std::ptr::null_mut();
        assert_eq!(t::sgtor_open(host.as_ptr(), 5223, id.as_ptr(), 0, -1, 0, 5000, &mut ok), t::OK);
        assert!(!ok.is_null());
        assert_eq!(t::sgtor_read(ok, std::ptr::null_mut(), 4, 10), t::ERR_ARG, "read: buf NULL");
        let mut b = [0u8; 1];
        assert_eq!(t::sgtor_read(ok, b.as_mut_ptr(), 1, t::TIMEOUT_MAX_MS + 1), t::ERR_ARG);
        assert_eq!(t::sgtor_write(ok, b.as_ptr(), 1, t::TIMEOUT_MAX_MS + 1), t::ERR_ARG);
        t::sgtor_close(ok);
    }
    srv.join();
}

/// Zero length: read() and write() with len 0 return 0 at once and change
/// nothing; 0 is returned in no other case.
#[test]
fn b1_zero_length() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|mut c| { c.write_all(b"abc").unwrap(); let mut b = [0u8; 8]; let _ = c.read(&mut b); });
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    std::thread::sleep(Duration::from_millis(100));
    let t0 = Instant::now();
    assert_eq!(t::read(&s, &mut [], t::TIMEOUT_MAX_MS), 0);
    assert_eq!(t::write(&s, &[], t::TIMEOUT_MAX_MS), 0);
    assert!(t0.elapsed() < Duration::from_millis(20), "len 0 returns at once");
    assert_eq!(read_exact(&s, 3, 1000), b"abc", "the data is still there");
    assert_eq!(t::read(&s, &mut [0u8; 4], 0), t::TIMEOUT, "nothing there: TIMEOUT, not 0");
    assert_eq!(t::write(&s, b"x", 0), 1);
    t::close(s);
    srv.join();
}

/// Partial reads: read() returns as soon as at least one byte is there, even
/// with the longest timeout, and the pieces come in order.
#[test]
fn b1_partial_read() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|mut c| {
        for d in b"0123456789" { c.write_all(&[*d]).unwrap(); std::thread::sleep(Duration::from_millis(30)); }
        let mut b = [0u8; 1]; let _ = c.read(&mut b);
    });
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    let mut b = [0u8; 64];
    let t0 = Instant::now();
    let n = t::read(&s, &mut b, t::TIMEOUT_MAX_MS);
    assert!(n >= 1 && n <= 10 && b[0] == b'0', "read returns with what is there ({n})");
    assert!(t0.elapsed() < Duration::from_secs(2));
    let mut got = n as usize;
    while got < 10 {
        let k = t::read(&s, &mut b[got..], 1000);
        assert!(k > 0, "read: {k}");
        got += k as usize;
    }
    assert_eq!(&b[..10], b"0123456789");
    t::close(s);
    srv.join();
}

fn pat(i: u64) -> u8 { (i.wrapping_mul(7) ^ (i >> 9)) as u8 }

/// Partial writes and write timeouts: write() accepts at most what fits,
/// returns TIMEOUT while the peer does not read, and every byte arrives once
/// and in order after the peer reads again.
#[test]
fn b1_partial_write_and_timeout() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let go = Arc::new(AtomicBool::new(false));
    let got = Arc::new(Mutex::new((0u64, true)));
    let (go2, got2) = (go.clone(), got.clone());
    let srv = Server::start(move |mut c| {
        while !go2.load(SeqCst) { std::thread::sleep(Duration::from_millis(5)); }
        let mut b = vec![0u8; 65536];
        loop {
            match c.read(&mut b) {
                Ok(0) | Err(_) => break,
                Ok(n) => { let mut g = got2.lock().unwrap(); for &x in &b[..n] { if x != pat(g.0) { g.1 = false; } g.0 += 1; } }
            }
        }
    });
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    let total: u64 = 8 << 20;
    let mut off = 0u64;
    let (mut partial, mut timeouts, mut first_timeout_at) = (false, 0, 0u64);
    while off < total {
        let piece: Vec<u8> = (off..total.min(off + 65536)).map(pat).collect();
        let n = t::write(&s, &piece, 50);
        if n > 0 {
            if (n as usize) < piece.len() { partial = true; }
            off += n as u64;
        } else if n == t::TIMEOUT {
            if timeouts == 0 { first_timeout_at = off; go.store(true, SeqCst); }
            timeouts += 1;
        } else {
            panic!("write error {n}");
        }
    }
    assert!(partial, "write accepted fewer bytes than offered");
    assert!(timeouts > 0 && first_timeout_at > 0, "TIMEOUT after progress while the peer did not read");
    // Let the writer drain, then end.
    let end = Instant::now() + Duration::from_secs(20);
    while got.lock().unwrap().0 < off && Instant::now() < end { std::thread::sleep(Duration::from_millis(20)); }
    t::close(s);
    srv.join();
    let g = got.lock().unwrap();
    assert_eq!(off, total);
    assert_eq!(g.0, total, "every byte arrived, once");
    assert!(g.1, "in order");
}

/// Read timeouts on the monotonic clock: TIMEOUT after about the time asked,
/// after progress too, and the next read continues where the last stopped.
#[test]
fn b1_read_timeout() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|mut c| {
        c.write_all(b"ABCDE").unwrap();
        std::thread::sleep(Duration::from_millis(600));
        c.write_all(b"FGHIJ").unwrap();
        let mut b = [0u8; 1]; let _ = c.read(&mut b);
    });
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    std::thread::sleep(Duration::from_millis(100));
    let mut b = [0u8; 16];
    assert_eq!(t::read(&s, &mut b[..10], 100), 5);
    let t0 = Instant::now();
    assert_eq!(t::read(&s, &mut b[5..10], 100), t::TIMEOUT);
    let dt = t0.elapsed();
    assert!(dt >= Duration::from_millis(95) && dt < Duration::from_millis(300), "TIMEOUT after {dt:?}");
    assert_eq!(read_exact(&s, 5, 3000), b"FGHIJ", "nothing lost or reordered");
    t::close(s);
    srv.join();
}

/// Open timeout: a connector that never completes gives TIMEOUT after the
/// connect timeout, and nothing is left open.
#[test]
fn b1_open_timeout() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|_| {});
    let (_, connected) = setup(srv.addr, Mode::Hang);
    let t0 = Instant::now();
    assert_eq!(t::open("relay.example", 5223, &iso(1), 300).err(), Some(t::TIMEOUT));
    let dt = t0.elapsed();
    assert!(dt >= Duration::from_millis(295) && dt < Duration::from_millis(600), "{dt:?}");
    assert_eq!(t::open("relay.example", 5223, &iso(1), 0).err(), Some(t::TIMEOUT), "timeout 0: poll");
    assert_eq!(connected.load(SeqCst), 0);
    drop(TcpStream::connect(srv.addr));
    srv.join();
}

/// Data before the end comes first: the peer sends 1000 bytes and ends the
/// stream; read() returns all of them, then CLOSED, and CLOSED again.
#[test]
fn b1_buffered_then_end() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|mut c| { let d: Vec<u8> = (0..1000u32).map(|i| i as u8).collect(); c.write_all(&d).unwrap(); });
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    std::thread::sleep(Duration::from_millis(200));
    let mut b = vec![0u8; 1500];
    let mut got = 0;
    let end = loop {
        let n = t::read(&s, &mut b[got..got + 7], 1000);
        if n > 0 { got += n as usize } else { break n }
    };
    assert_eq!(got, 1000);
    assert!(b[..1000].iter().enumerate().all(|(i, &x)| x == i as u8));
    assert_eq!(end, t::CLOSED);
    assert_eq!(t::read(&s, &mut b[..1], 0), t::CLOSED);
    assert_eq!(t::write(&s, b"x", 0), t::CLOSED, "a Tor stream ends both ways");
    t::close(s);
    srv.join();
}

/// shutdown() from another task: a pending read and a pending write return
/// CLOSED within 500 ms; later calls too; shutdown() is idempotent.
#[test]
fn b1_shutdown_within_500ms() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|c| { std::thread::sleep(Duration::from_secs(3)); drop(c) });
    setup(srv.addr, Mode::Loopback);
    let s: &'static t::Stream = Box::leak(open("relay.example"));
    let p = s as *const t::Stream as usize;
    let th = std::thread::spawn(move || { std::thread::sleep(Duration::from_millis(200)); t::shutdown(unsafe { &*(p as *const t::Stream) }); Instant::now() });
    let r = t::read(s, &mut [0u8; 4], 10_000);
    let returned = Instant::now();
    let shut_at = th.join().unwrap();
    let late = returned.saturating_duration_since(shut_at);
    assert_eq!(r, t::CLOSED);
    assert!(late < Duration::from_millis(u64::from(t::CANCEL_MAX_MS)), "{late:?} after shutdown");
    assert_eq!(t::read(s, &mut [0u8; 1], 0), t::CLOSED);
    assert_eq!(t::write(s, b"x", 0), t::CLOSED);
    t::shutdown(s);
    t::shutdown(s);
    assert_eq!(t::read(s, &mut [0u8; 1], 0), t::CLOSED);
    t::close(unsafe { Box::from_raw(p as *mut t::Stream) });
    srv.join();

    // A pending write (the peer never reads, the buffer is full).
    let srv = Server::start(|c| { std::thread::sleep(Duration::from_secs(3)); drop(c) });
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    let big = vec![0u8; 1 << 20];
    while t::write(&s, &big, 20) > 0 {}
    let p = &*s as *const t::Stream as usize;
    let th = std::thread::spawn(move || { std::thread::sleep(Duration::from_millis(200)); t::shutdown(unsafe { &*(p as *const t::Stream) }); Instant::now() });
    let r = t::write(&s, &big, 10_000);
    let returned = Instant::now();
    let shut_at = th.join().unwrap();
    assert_eq!(r, t::CLOSED);
    assert!(returned.saturating_duration_since(shut_at) < Duration::from_millis(500));
    t::close(s);
    srv.join();
}

/// shutdown() and close() at the same time, as the core's registry allows:
/// shutdown only on registered streams under a mutex, the owner removes the
/// stream under the same mutex, then closes. Many rounds, no crash or hang.
#[test]
fn b1_close_after_shutdown_race() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = l.local_addr().unwrap();
    let stop = Arc::new(AtomicBool::new(false));
    let stop2 = stop.clone();
    let acc = std::thread::spawn(move || {
        l.set_nonblocking(true).unwrap();
        let mut keep = Vec::new();
        while !stop2.load(SeqCst) {
            if let Ok((c, _)) = l.accept() { keep.push(c); if keep.len() > 64 { keep.clear(); } }
            else { std::thread::sleep(Duration::from_millis(1)); }
        }
    });
    setup(addr, Mode::Loopback);
    let reg: Arc<Mutex<usize>> = Arc::new(Mutex::new(0));
    let (reg2, stop3) = (reg.clone(), stop.clone());
    let shutdowns = Arc::new(AtomicUsize::new(0));
    let sd = shutdowns.clone();
    let shooter = std::thread::spawn(move || {
        while !stop3.load(SeqCst) {
            let g = reg2.lock().unwrap();
            if *g != 0 { t::shutdown(unsafe { &*(*g as *const t::Stream) }); sd.fetch_add(1, SeqCst); }
            drop(g);
            std::thread::yield_now();
        }
    });
    let rounds = 300;
    for i in 0..rounds {
        let s = open("relay.example");
        let p = Box::into_raw(s) as usize;
        *reg.lock().unwrap() = p;
        if i % 2 == 0 { let _ = t::read(unsafe { &*(p as *const t::Stream) }, &mut [0u8; 1], 5); }
        *reg.lock().unwrap() = 0;
        t::close(unsafe { Box::from_raw(p as *mut t::Stream) });
    }
    stop.store(true, SeqCst);
    shooter.join().unwrap();
    acc.join().unwrap();
    assert!(shutdowns.load(SeqCst) > 0, "shutdowns ran during the rounds");
    std::thread::sleep(Duration::from_millis(100));
    assert_eq!(t::counters().live.load(SeqCst), 0, "every stream freed");
}

/// cancel_opens(): opens in progress return CANCELLED within 500 ms; an open
/// whose connect completes after the cancel returns CANCELLED and leaves
/// nothing open; an open started after the cancel is normal.
#[test]
fn b1_cancel_opens() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|_| {});
    setup(srv.addr, Mode::Hang);
    let ths: Vec<_> = (0..3).map(|i| std::thread::spawn(move || {
        let r = t::open("relay.example", 5223, &iso(i), 60_000).err();
        (r, Instant::now())
    })).collect();
    std::thread::sleep(Duration::from_millis(200));
    let at = Instant::now();
    t::cancel_opens();
    assert!(at.elapsed() < Duration::from_millis(10), "cancel_opens returns at once");
    for th in ths {
        let (r, when) = th.join().unwrap();
        assert_eq!(r, Some(t::CANCELLED));
        assert!(when.saturating_duration_since(at) < Duration::from_millis(500));
    }
    drop(TcpStream::connect(srv.addr));
    srv.join();

    // The connect completes while cancel_opens() is called: CANCELLED, and
    // the peer sees the stream end at once (nothing stays open).
    let ended = Arc::new(AtomicBool::new(false));
    let e2 = ended.clone();
    let srv = Server::start(move |mut c| {
        c.set_read_timeout(Some(Duration::from_secs(3))).unwrap();
        let mut b = [0u8; 1];
        if matches!(c.read(&mut b), Ok(0)) { e2.store(true, SeqCst); }
    });
    let (_, connected) = setup(srv.addr, Mode::CancelThenSucceed);
    assert_eq!(t::open("relay.example", 5223, &iso(9), 60_000).err(), Some(t::CANCELLED));
    srv.join();
    assert_eq!(connected.load(SeqCst), 1, "the connect itself succeeded");
    assert!(ended.load(SeqCst), "the stream of a cancelled open is closed at once");
    assert_eq!(t::counters().live.load(SeqCst), 0);

    // Later opens are normal.
    let srv = Server::start(|_| std::thread::sleep(Duration::from_millis(200)));
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    t::close(s);
    srv.join();
}

/// Streams ended by the transport (circuit lost; Tor stopped): the stream
/// stays allocated, buffered bytes come first, then ERR_IO (failure) or
/// CLOSED (Tor stopped), for read and write; the owner still closes it.
#[test]
fn b1_ended_by_transport() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|mut c| { c.write_all(b"hello").unwrap(); std::thread::sleep(Duration::from_secs(2)); });
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    std::thread::sleep(Duration::from_millis(150));
    t::end_all(t::ERR_IO);
    assert_eq!(read_exact(&s, 5, 1000), b"hello", "buffered bytes first");
    assert_eq!(t::read(&s, &mut [0u8; 4], 100), t::ERR_IO);
    assert_eq!(t::write(&s, b"x", 100), t::ERR_IO);
    t::close(s);
    srv.join();

    let srv = Server::start(|_| std::thread::sleep(Duration::from_secs(2)));
    setup(srv.addr, Mode::Loopback);
    let s = open("relay.example");
    t::uninstall();
    t::set_status(t::STATE_OFF, 0, "Tor off");
    assert_eq!(t::read(&s, &mut [0u8; 4], 100), t::CLOSED, "Tor stopped: orderly end");
    assert_eq!(t::open("relay.example", 5223, &iso(1), 1000).err(), Some(t::NOT_READY));
    t::close(s);
    srv.join();
}

/// Ownership transfer: a stream opened on one thread is handed to another
/// through a channel (which orders memory) and used and closed there.
#[test]
fn b1_ownership_transfer() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|mut c| {
        let mut b = [0u8; 4];
        let mut n = 0;
        while n < 4 { n += c.read(&mut b[n..]).unwrap(); }
        c.write_all(&b).unwrap();
        std::thread::sleep(Duration::from_millis(200));
    });
    setup(srv.addr, Mode::Loopback);
    let (tx, rx) = std::sync::mpsc::channel::<usize>();
    let opener = std::thread::spawn(move || {
        let s = open("relay.example");
        assert_eq!(t::write(&s, b"ping", 1000), 4);
        tx.send(Box::into_raw(s) as usize).unwrap();
    });
    let p = rx.recv().unwrap();
    opener.join().unwrap();
    let user = std::thread::spawn(move || {
        let s = unsafe { Box::from_raw(p as *mut t::Stream) };
        let echo = read_exact(&s, 4, 2000);
        t::close(s);
        echo
    });
    assert_eq!(user.join().unwrap(), b"ping");
    srv.join();
}

/// Epoch behaviour, transport side: while the transport is not READY every
/// open returns NOT_READY (the core then waits), and a stream of an earlier
/// Tor session (the core's previous epoch) never comes back to life after a
/// restart; new opens after the restart are normal.
#[test]
fn b1_epoch_not_ready_and_restart() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let srv = Server::start(|_| std::thread::sleep(Duration::from_secs(1)));
    setup(srv.addr, Mode::Loopback);
    t::set_status(t::STATE_STARTING, 40, "bootstrapping");
    assert_eq!(t::open("relay.example", 5223, &iso(1), 1000).err(), Some(t::NOT_READY));
    t::set_status(t::STATE_WAITING_NETWORK, 0, "no network");
    assert_eq!(t::open("relay.example", 5223, &iso(1), 1000).err(), Some(t::NOT_READY));
    t::set_status(t::STATE_READY, 100, "ready");
    let old = open("relay.example");
    t::uninstall();
    srv.join();
    let srv = Server::start(|mut c| { c.write_all(b"new").unwrap(); std::thread::sleep(Duration::from_millis(300)); });
    setup(srv.addr, Mode::Loopback);
    assert_eq!(t::read(&old, &mut [0u8; 4], 50), t::CLOSED, "an old stream stays ended");
    let new = open("relay.example");
    assert_eq!(read_exact(&new, 3, 2000), b"new");
    t::close(old);
    t::close(new);
    srv.join();
}

// ---------------------------------------------------------------------------
// B2: names
// ---------------------------------------------------------------------------

/// Onion names go to the onion client, DNS names and IPv4 literals to an
/// exit as text (never resolved here); case and a root dot are normalised.
#[test]
fn b2_names() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let onion = "abcdefghijklmnopqrstuvwxyz234567abcdefghijklmnopqrstuvwx.onion";
    assert_eq!(t::classify(onion), Ok(Target::Onion(onion.into())));
    assert_eq!(t::classify(&format!("{}.", onion.to_ascii_uppercase())), Ok(Target::Onion(onion.into())));
    assert_eq!(t::classify("smp.example.org"), Ok(Target::Exit("smp.example.org".into())));
    assert_eq!(t::classify("192.0.2.7"), Ok(Target::Exit("192.0.2.7".into())));
    assert_eq!(t::classify("short.onion"), Err(t::ERR_UNREACHABLE), "not a v3 onion name");
    assert_eq!(t::classify(""), Err(t::ERR_ARG));
    assert_eq!(t::classify("a b"), Err(t::ERR_ARG));
    // At the connector boundary: the host arrives as text, unresolved.
    let srv = Server::start(|_| {});
    let (seen, _) = setup(srv.addr, Mode::Loopback);
    for h in ["smp.example.org", "192.0.2.7", onion] { if let Ok(s) = t::open(h, 5223, &iso(1), 2000) { t::close(s) } }
    let calls: Vec<Target> = seen.lock().unwrap().calls.iter().map(|c| c.0.clone()).collect();
    assert_eq!(calls, vec![Target::Exit("smp.example.org".into()), Target::Exit("192.0.2.7".into()), Target::Onion(onion.into())]);
    drop(TcpStream::connect(srv.addr));
    srv.join();
}

// ---------------------------------------------------------------------------
// B3: isolation
// ---------------------------------------------------------------------------

/// Different tuples (any field) get different isolation groups, equal tuples
/// the same group; the Arti side gives different groups different tokens.
#[test]
fn b3_isolation() {
    let _g = SERIAL.lock().unwrap_or_else(|p| p.into_inner());
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = l.local_addr().unwrap();
    let acc = std::thread::spawn(move || { let mut k = Vec::new(); for _ in 0..7 { if let Ok((c, _)) = l.accept() { k.push(c) } } });
    let (seen, _) = setup(addr, Mode::Loopback);
    let base = Isolation { relay_id: [1; 32], purpose: 1, peer_slot: 3, slot_generation: 0 };
    let mut other_relay = base; other_relay.relay_id[31] = 2;
    let mut other_purpose = base; other_purpose.purpose = 0;
    let mut other_slot = base; other_slot.peer_slot = 4;
    let mut other_gen = base; other_gen.slot_generation = 1;
    let tuples = [base, base, other_relay, other_purpose, other_slot, other_gen, base];
    let mut streams = Vec::new();
    for iso in &tuples { streams.push(t::open("relay.example", 5223, iso, 2000).expect("open")); }
    let groups: Vec<u64> = seen.lock().unwrap().calls.iter().map(|c| c.2).collect();
    assert_eq!(groups[0], groups[1], "equal tuples: same group");
    assert_eq!(groups[0], groups[6]);
    for i in 2..6 { assert_ne!(groups[0], groups[i], "tuple {i} differs in one field: other group"); }
    let distinct: std::collections::HashSet<_> = groups.iter().collect();
    assert_eq!(distinct.len(), 5);
    for s in streams { t::close(s) }
    acc.join().unwrap();
    // Token side (Arti): one token per group, different groups never equal.
    let tm = p4_tor::sgtor::tokens::TokenMap::default();
    let (a, b, a2) = (tm.token(1), tm.token(2), tm.token(1));
    assert_eq!(a, a2);
    assert_ne!(a, b);
}

/// B3: a renewed group token differs from the old one and from every other
/// group's, and the group keeps it (the exit retry in `arti.rs`).
#[test]
fn b3_renew_after_exit_failure() {
    use p4_tor::sgtor::tokens::TokenMap;
    let m = TokenMap::default();
    let a = m.token(1);
    let b = m.token(2);
    assert_eq!(a, m.token(1));
    let a2 = m.renew(1);
    assert_ne!(a, a2);
    assert_ne!(a2, b);
    assert_eq!(a2, m.token(1));
    assert_eq!(b, m.token(2));
}

// #096: the status for simplego_tor_status.h reads Arti's bootstrap text.
// These pin the forms this Arti writes (arti-client status.rs, tor-dirmgr
// event.rs, tor-chanmgr event.rs); a change there fails here first.
mod status_text {
    use p4_tor::sgtor::status::{self as s, DirStage};

    #[test]
    fn status_text_fetching_microdescriptors() {
        let (conn, cur, next) = s::parse("38%: connecting successfully; directory is fetching microdescriptors (1234/7012)").unwrap();
        assert!(conn);
        assert_eq!(cur, DirStage { stage: s::STAGE_MICRODESCS, done: 1234, total: 7012 });
        assert!(next.is_none());
    }

    #[test]
    fn status_text_certificates_and_consensus() {
        let (conn, cur, _) = s::parse("10%: handshaking with Tor relays; directory is fetching authority certificates (3/9)").unwrap();
        assert!(!conn);
        assert_eq!(cur, DirStage { stage: s::STAGE_CERTS, done: 3, total: 9 });
        let (conn, cur, _) = s::parse("0%: connecting to the internet; directory is fetching a consensus").unwrap();
        assert!(!conn);
        assert_eq!(cur.stage, s::STAGE_CONSENSUS);
        let (_, cur, _) = s::parse("0%: connecting to the internet; not downloading").unwrap();
        assert_eq!(cur.stage, s::STAGE_NONE);
    }

    #[test]
    fn status_text_update_in_background() {
        let text = "100%: connecting successfully; directory is usable, fresh until 2026-12-11 12:00:00 UTC, and valid until \
                    2026-12-11 14:00:00 UTC; next directory is fetching microdescriptors (350/700)";
        let (conn, cur, next) = s::parse(text).unwrap();
        assert!(conn);
        assert_eq!(cur.stage, s::STAGE_USABLE);
        let next = next.unwrap();
        assert_eq!(next, DirStage { stage: s::STAGE_MICRODESCS, done: 350, total: 700 });
        assert_eq!(s::next_pct(&next), 50);
    }

    #[test]
    fn status_text_stuck_names_no_stage() {
        assert!(s::parse("Stuck at 15%: We seem to be offline").is_none());
    }

    #[test]
    fn status_reasons() {
        use arti_client::status::BlockageKind as K;
        assert_eq!(s::arti_blocked(None), s::BLOCKED_NONE);
        assert_eq!(s::arti_blocked(Some(&K::Offline)), s::BLOCKED_NO_NETWORK);
        assert_eq!(s::arti_blocked(Some(&K::CantReachTor)), s::BLOCKED_GUARD_UNREACHABLE);
        assert_eq!(s::arti_blocked(Some(&K::ClockSkewed)), s::BLOCKED_CLOCK);
        assert_eq!(s::clock_blocked("outside_consensus"), s::BLOCKED_DIR_EXPIRED);
        assert_eq!(s::clock_blocked("inconsistent"), s::BLOCKED_CLOCK);
    }

    #[test]
    fn status_raw_has_no_room_for_identities() {
        // 72 bytes of stages, counts and ages; the field list is checked by
        // components/simplego_tor/test/test_status_header.py.
        assert_eq!(std::mem::size_of::<s::Raw>(), s::RAW_SIZE);
        assert_eq!(s::RAW_SIZE, 72);
    }
}
