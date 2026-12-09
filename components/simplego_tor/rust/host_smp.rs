//! PC twin of the SimpleGo Tor transport (#086 B6), LAB ONLY.
//!
//! Usage: host-smp WORKDIR RELAYS_JSON [checks] [socks=PORT] [hold=MINUTES]
//!
//! WORKDIR holds a warm Guard state and directory file as host-warm uses
//! them. RELAYS_JSON is the private relay file (never printed). The twin
//! bootstraps the lab client, installs the transport engine with the Arti
//! connector, and then:
//!
//! * checks: the live rules of B2 and B3 through the same `transport.rs` the
//!   board runs. SMP over an exit (DNS name) and over an onion name: TLS 1.3
//!   with ALPN "smp/1", the CA pinned by its SHA-256 as the core pins it, and
//!   the relay's first 16384-byte SMP block read. (The CertificateVerify
//!   signature is not checked here: ring has no Ed448. The board's wolfSSL
//!   checks it.) An IPv4 literal through an exit. Isolation: different
//!   tuples get different circuits, equal tuples may share one.
//! * socks=PORT: a SOCKS5 listener on 127.0.0.1 for the SimpleX CLI's onion
//!   names (`--socks-proxy=127.0.0.1:PORT --socks-mode=onion`), every
//!   connection through the same engine.
//!
//! Output rows start with "SG86 "; hosts, keys and addresses never appear.
use futures_rustls::rustls;
use p4_tor::sgtor::{arti::ArtiConnector, transport as t};
use p4_tor::{client, dirflash, live, warm, wire};
use serde_json::{Value, json};
use std::io::{Read, Write};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

struct Host { wire: Arc<wire::Counters>, start: Instant }
impl client::Sink for Host {
    fn emit(&self, row: Value) { println!("SG86 {row}"); }
    fn resources(&self) -> Value {
        json!({"t_ms":self.start.elapsed().as_millis() as u64,"rx":self.wire.rx.load(std::sync::atomic::Ordering::Relaxed),
               "connects":self.wire.connects.load(std::sync::atomic::Ordering::Relaxed)})
    }
}

/// Blocking std::io over a transport stream, as the core's wolfSSL I/O maps it.
struct Io<'a>(&'a t::Stream);
impl Read for Io<'_> {
    fn read(&mut self, b: &mut [u8]) -> std::io::Result<usize> {
        match t::read(self.0, b, 60_000) {
            n if n > 0 => Ok(n as usize),
            t::CLOSED => Ok(0),
            t::TIMEOUT => Err(std::io::ErrorKind::TimedOut.into()),
            e => Err(std::io::Error::other(format!("transport {e}"))),
        }
    }
}
impl Write for Io<'_> {
    fn write(&mut self, b: &[u8]) -> std::io::Result<usize> {
        match t::write(self.0, b, 60_000) {
            n if n > 0 => Ok(n as usize),
            t::TIMEOUT => Err(std::io::ErrorKind::TimedOut.into()),
            e => Err(std::io::Error::other(format!("transport {e}"))),
        }
    }
    fn flush(&mut self) -> std::io::Result<()> { Ok(()) }
}

/// Accepts the chain only if the CA (second certificate) hashes to the keyHash.
#[derive(Debug)]
struct PinCa { key: [u8; 32], matched: Mutex<Option<bool>> }
impl rustls::client::danger::ServerCertVerifier for PinCa {
    fn verify_server_cert(&self, _ee: &rustls::pki_types::CertificateDer<'_>, inter: &[rustls::pki_types::CertificateDer<'_>],
                          _name: &rustls::pki_types::ServerName<'_>, _ocsp: &[u8], _now: rustls::pki_types::UnixTime)
                          -> Result<rustls::client::danger::ServerCertVerified, rustls::Error> {
        let ok = inter.len() == 1 && ring::digest::digest(&ring::digest::SHA256, inter[0].as_ref()).as_ref() == self.key;
        *self.matched.lock().unwrap() = Some(ok);
        if ok { Ok(rustls::client::danger::ServerCertVerified::assertion()) }
        else { Err(rustls::Error::General("CA does not match the keyHash".into())) }
    }
    fn verify_tls12_signature(&self, _m: &[u8], _c: &rustls::pki_types::CertificateDer<'_>, _d: &rustls::DigitallySignedStruct)
                              -> Result<rustls::client::danger::HandshakeSignatureValid, rustls::Error> {
        Err(rustls::Error::General("TLS 1.2".into()))
    }
    fn verify_tls13_signature(&self, _m: &[u8], _c: &rustls::pki_types::CertificateDer<'_>, _d: &rustls::DigitallySignedStruct)
                              -> Result<rustls::client::danger::HandshakeSignatureValid, rustls::Error> {
        Ok(rustls::client::danger::HandshakeSignatureValid::assertion())
    }
    fn supported_verify_schemes(&self) -> Vec<rustls::SignatureScheme> {
        use rustls::SignatureScheme as S;
        vec![S::ED25519, S::ED448, S::ECDSA_NISTP256_SHA256, S::ECDSA_NISTP384_SHA384, S::RSA_PSS_SHA256]
    }
}

fn key_of(b64: &str) -> anyhow::Result<[u8; 32]> {
    let s = b64.trim_end_matches('=').replace('+', "-").replace('/', "_");
    let mut out = Vec::new();
    let mut acc = 0u32;
    let mut bits = 0;
    for c in s.bytes() {
        let v = match c { b'A'..=b'Z' => c - b'A', b'a'..=b'z' => c - b'a' + 26, b'0'..=b'9' => c - b'0' + 52, b'-' => 62, b'_' => 63,
                          _ => anyhow::bail!("keyHash") } as u32;
        acc = (acc << 6) | v;
        bits += 6;
        if bits >= 8 { bits -= 8; out.push((acc >> bits) as u8); }
    }
    out.try_into().map_err(|_| anyhow::anyhow!("keyHash length"))
}

fn iso(key: &[u8; 32], purpose: u32, slot: i16, generation: u32) -> t::Isolation {
    t::Isolation { relay_id: *key, purpose, peer_slot: if purpose == 1 { slot } else { -1 }, slot_generation: if purpose == 1 { generation } else { 0 } }
}

/// One SMP connection through the transport: open, TLS, first SMP block.
fn smp_check(what: &str, host: &str, port: u16, key: [u8; 32], sink: &Arc<dyn client::Sink>) -> Value {
    let t0 = Instant::now();
    let s = match t::open(host, port, &iso(&key, 0, -1, 0), 120_000) {
        Ok(s) => s,
        Err(e) => return json!({"event":"smp_check","what":what,"ok":false,"open_rc":e,"open_ms":t0.elapsed().as_millis() as u64}),
    };
    let open_ms = t0.elapsed().as_millis() as u64;
    let pin = Arc::new(PinCa { key, matched: Mutex::new(None) });
    let mut cfg = rustls::ClientConfig::builder_with_protocol_versions(&[&rustls::version::TLS13])
        .dangerous().with_custom_certificate_verifier(pin.clone()).with_no_client_auth();
    cfg.alpn_protocols = vec![b"smp/1".to_vec()];
    let name = rustls::pki_types::ServerName::try_from(host.to_string()).expect("name");
    let result = (|| -> anyhow::Result<(u64, u64, usize, Option<Vec<u8>>)> {
        let mut conn = rustls::ClientConnection::new(Arc::new(cfg), name)?;
        let mut io = Io(&s);
        let mut tls = rustls::Stream::new(&mut conn, &mut io);
        tls.flush()?;
        while tls.conn.is_handshaking() { tls.conn.complete_io(tls.sock)?; }
        let tls_ms = t0.elapsed().as_millis() as u64;
        let alpn = tls.conn.alpn_protocol().map(|a| a.to_vec());
        let mut block = vec![0u8; 16384];
        tls.read_exact(&mut block)?;
        Ok((tls_ms, t0.elapsed().as_millis() as u64, block.len(), alpn))
    })();
    t::close(s);
    let _ = sink;
    match result {
        Ok((tls_ms, block_ms, n, alpn)) => json!({"event":"smp_check","what":what,"ok":true,"open_ms":open_ms,"tls_ms":tls_ms,
            "block_ms":block_ms,"block_bytes":n,"ca_pinned":*pin.matched.lock().unwrap(),"alpn_smp1":alpn.as_deref()==Some(b"smp/1".as_slice())}),
        Err(e) => json!({"event":"smp_check","what":what,"ok":false,"open_ms":open_ms,"error":format!("{e:#}"),"ca_pinned":*pin.matched.lock().unwrap()}),
    }
}

/// SOCKS5 (no authentication, CONNECT) on 127.0.0.1:port through the engine.
fn socks(port: u16, sink: Arc<dyn client::Sink>) -> anyhow::Result<()> {
    let l = std::net::TcpListener::bind(("127.0.0.1", port))?;
    sink.emit(json!({"event":"socks_listening","port":port}));
    let n = Arc::new(std::sync::atomic::AtomicU32::new(0));
    for c in l.incoming() {
        let Ok(mut c) = c else { continue };
        let (sink, n) = (sink.clone(), n.clone());
        std::thread::spawn(move || {
            let id = n.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            let r = (|| -> anyhow::Result<()> {
                let mut h = [0u8; 2];
                c.read_exact(&mut h)?;
                anyhow::ensure!(h[0] == 5, "SOCKS version");
                let mut m = vec![0u8; h[1] as usize];
                c.read_exact(&mut m)?;
                // The SimpleX CLI isolates its sessions by SOCKS username and password
                // (as Tor's IsolateSOCKSAuth): they become part of the isolation key.
                let mut auth = Vec::new();
                if m.contains(&2) {
                    c.write_all(&[5, 2])?;
                    let mut v = [0u8; 2];
                    c.read_exact(&mut v)?;
                    anyhow::ensure!(v[0] == 1, "auth version");
                    let mut u = vec![0u8; v[1] as usize];
                    c.read_exact(&mut u)?;
                    let mut pl = [0u8; 1];
                    c.read_exact(&mut pl)?;
                    let mut pw = vec![0u8; pl[0] as usize];
                    c.read_exact(&mut pw)?;
                    c.write_all(&[1, 0])?;
                    auth.extend_from_slice(&u);
                    auth.push(0);
                    auth.extend_from_slice(&pw);
                } else if m.contains(&0) {
                    c.write_all(&[5, 0])?;
                } else {
                    c.write_all(&[5, 0xff])?;
                    anyhow::bail!("no acceptable method");
                }
                let mut q = [0u8; 4];
                c.read_exact(&mut q)?;
                anyhow::ensure!(q[0] == 5 && q[1] == 1, "only CONNECT");
                let host = match q[3] {
                    1 => { let mut a = [0u8; 4]; c.read_exact(&mut a)?; std::net::Ipv4Addr::from(a).to_string() }
                    3 => { let mut l = [0u8; 1]; c.read_exact(&mut l)?; let mut d = vec![0u8; l[0] as usize]; c.read_exact(&mut d)?; String::from_utf8(d)? }
                    _ => anyhow::bail!("address type"),
                };
                let mut p = [0u8; 2];
                c.read_exact(&mut p)?;
                let port = u16::from_be_bytes(p);
                // One isolation tuple per destination and SOCKS credentials: the CLI's
                // relays and sessions never share a circuit.
                let mut key = [0u8; 32];
                let mut id_in = format!("{host}:{port}").into_bytes();
                id_in.push(0);
                id_in.extend_from_slice(&auth);
                key.copy_from_slice(ring::digest::digest(&ring::digest::SHA256, &id_in).as_ref());
                let t0 = Instant::now();
                let s = match t::open(&host, port, &iso(&key, 3, -1, 0), 120_000) {
                    Ok(s) => s,
                    Err(e) => { let _ = c.write_all(&[5, 4, 0, 1, 0, 0, 0, 0, 0, 0]); anyhow::bail!("open {e}") }
                };
                c.write_all(&[5, 0, 0, 1, 0, 0, 0, 0, 0, 0])?;
                sink.emit(json!({"event":"socks_open","id":id,"onion":host.ends_with(".onion"),"ms":t0.elapsed().as_millis() as u64}));
                let s: &'static t::Stream = Box::leak(s);
                let mut c2 = c.try_clone()?;
                let up = std::thread::spawn(move || {
                    let mut b = vec![0u8; 16384];
                    loop {
                        match c2.read(&mut b) {
                            Ok(0) | Err(_) => { t::shutdown(s); break }
                            Ok(n) => { let mut o = 0; while o < n { let w = t::write(s, &b[o..n], 60_000); if w <= 0 { return; } o += w as usize; } }
                        }
                    }
                });
                let mut b = vec![0u8; 16384];
                loop {
                    let r = t::read(s, &mut b, 60_000);
                    if r > 0 { if c.write_all(&b[..r as usize]).is_err() { t::shutdown(s); break } }
                    else if r == t::TIMEOUT { continue } else { break }
                }
                let _ = c.shutdown(std::net::Shutdown::Both);
                let _ = up.join();
                t::close(unsafe { Box::from_raw(s as *const t::Stream as *mut t::Stream) });
                Ok(())
            })();
            if let Err(e) = r { sink.emit(json!({"event":"socks_error","id":id,"error":format!("{e:#}")})); }
        });
    }
    Ok(())
}

fn main() -> anyhow::Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let dir = std::path::PathBuf::from(args.first().expect("WORKDIR"));
    let relays: Value = serde_json::from_slice(&std::fs::read(args.get(1).expect("RELAYS_JSON"))?)?;
    let checks = args.iter().any(|a| a == "checks");
    let socks_port = args.iter().find_map(|a| a.strip_prefix("socks=")).and_then(|p| p.parse::<u16>().ok());
    let hold = args.iter().find_map(|a| a.strip_prefix("hold=")).and_then(|m| m.parse::<u64>().ok()).unwrap_or(0);
    let probe = args.iter().find_map(|a| a.strip_prefix("probe=")).and_then(|m| m.parse::<u32>().ok()).unwrap_or(0);
    unsafe { std::env::set_var("ARTI_STATE_TEST_DIR", dir.join("state")) };
    // Arti's own log on stderr when P4TOR_LOG is set (an EnvFilter, e.g. tor_hsclient=debug).
    if std::env::var_os("P4TOR_LOG").is_some() {
        tracing_subscriber::fmt().with_env_filter(tracing_subscriber::EnvFilter::from_env("P4TOR_LOG"))
            .with_writer(std::io::stderr).init();
    }
    let _ = rustls::crypto::ring::default_provider().install_default();
    let counters = Arc::new(wire::Counters::default());
    let sink: Arc<dyn client::Sink> = Arc::new(Host { wire: counters.clone(), start: Instant::now() });
    // Rows of the engine go to the same output; stream_open rows are also kept here.
    let rows: Arc<Mutex<Vec<Value>>> = Arc::new(Mutex::new(Vec::new()));
    { let (sink, rows) = (sink.clone(), rows.clone()); t::set_logger(Box::new(move |r| { rows.lock().unwrap().push(r.clone()); sink.emit(r) })); }
    t::set_status(t::STATE_STARTING, 0, "bootstrapping");
    let state = warm::open_state(false)?;
    warm::check_floor(&state, std::time::SystemTime::now())?;
    let flash: Arc<dyn dirflash::Flash> = Arc::new(dirflash::FileFlash::open(&dir.join("dir.bin"))?);
    let (loaded, _dirs) = dirflash::load(flash);
    sink.emit(json!({"event":"dir_loaded","slot":loaded.slot.is_some()}));
    use tor_rtcompat::tokio::{PlatformTime, Source};
    let clock = Arc::new(PlatformTime::cold(true));
    clock.update(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_millis() as i64, Source::Manual, false)?;
    let tokio_rt = tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_time().build()?;
    let client = tokio_rt.block_on(async {
        let rt = live::runtime(clock, 8, counters.clone(), Some(wire::Link::new(true)))?;
        let client = warm::build(rt, None)?;
        // B1 epoch rule on live Tor: not ready before the bootstrap.
        let early = t::open("smp.invalid", 5223, &iso(&[0; 32], 0, -1, 0), 1000).err();
        sink.emit(json!({"event":"open_before_ready","rc":early}));
        let boot = client::bootstrap(&client, &sink, false).await?;
        sink.emit(json!({"event":"ready","bootstrap_ms":boot.as_millis() as u64}));
        Ok::<_, anyhow::Error>(client)
    })?;
    t::install(tokio_rt.handle().clone(), ArtiConnector::new(client.clone()));
    t::set_status(t::STATE_READY, 100, "ready");

    if checks {
        let dns = &relays["dns"];
        let on = &relays["onion"];
        let dkey = key_of(dns["key"].as_str().unwrap_or(""))?;
        let okey = key_of(on["key"].as_str().unwrap_or(""))?;
        let dhost = dns["host"].as_str().unwrap_or("");
        let ohost = on["onion_host"].as_str().unwrap_or("");
        sink.emit(smp_check("exit_dns", dhost, 5223, dkey, &sink));
        sink.emit(smp_check("onion", ohost, 5223, okey, &sink));
        // IPv4 literal through an exit (a public anycast resolver's HTTPS port).
        let t0 = Instant::now();
        let r = t::open("1.1.1.1", 443, &iso(&[9; 32], 3, -1, 0), 120_000);
        sink.emit(json!({"event":"ipv4_literal","ok":r.is_ok(),"rc":r.as_ref().err(),"ms":t0.elapsed().as_millis() as u64}));
        if let Ok(s) = r { t::close(s) }
        // Isolation on live circuits.
        rows.lock().unwrap().clear();
        let tuples = [("main", iso(&dkey, 0, -1, 0)), ("peer0", iso(&dkey, 1, 0, 0)), ("peer0_again", iso(&dkey, 1, 0, 0)),
                      ("peer1", iso(&dkey, 1, 1, 0)), ("peer0_gen1", iso(&dkey, 1, 0, 1)), ("main_other_relay", iso(&okey, 0, -1, 0))];
        let mut open = Vec::new();
        for (_, i) in &tuples { if let Ok(s) = t::open(dhost, 5223, i, 120_000) { open.push(s) } }
        let circs: Vec<Option<String>> = rows.lock().unwrap().iter().filter(|r| r["event"] == "stream_open").map(|r| r["circ"].as_str().map(str::to_string)).collect();
        let names: Vec<&str> = tuples.iter().map(|x| x.0).collect();
        let mut distinct_ok = true;
        for i in 0..circs.len() { for j in i + 1..circs.len() {
            let equal_tuple = tuples[i].1 == tuples[j].1;
            if !equal_tuple && circs[i].is_some() && circs[i] == circs[j] { distinct_ok = false; }
        } }
        sink.emit(json!({"event":"isolation","tuples":names,"circuits":circs,"different_tuples_different_circuits":distinct_ok,
                         "equal_tuples_shared":circs.len() > 2 && circs[1].is_some() && circs[1] == circs[2]}));
        for s in open { t::close(s) }
        sink.emit(json!({"event":"transport_counters","c":t::counters_json()}));
    }
    if probe > 0 {
        // Exit reachability of the DNS relay: fresh isolation per try, so each try is a new circuit and usually a new exit.
        let dns = &relays["dns"];
        let dhost = dns["host"].as_str().unwrap_or("");
        for port in [5223u16, 443] {
            let (mut ok, mut ms_ok) = (0u32, Vec::new());
            let mut fail: std::collections::BTreeMap<i32, u32> = Default::default();
            for k in 0..probe {
                let t0 = Instant::now();
                match t::open(dhost, port, &iso(&[0x40; 32], 1, k as i16, port as u32), 60_000) {
                    Ok(s) => { ok += 1; ms_ok.push(t0.elapsed().as_millis() as u64); t::close(s) }
                    Err(c) => *fail.entry(c).or_default() += 1,
                }
            }
            sink.emit(json!({"event":"exit_probe","port":port,"tries":probe,"ok":ok,"open_ms_ok":ms_ok,"fail_by_rc":fail}));
        }
        let t0 = Instant::now();
        let r = t::open("1.1.1.1", 443, &iso(&[9; 32], 3, -1, 1), 60_000);
        sink.emit(json!({"event":"exit_probe_control","ok":r.is_ok(),"ms":t0.elapsed().as_millis() as u64}));
        if let Ok(s) = r { t::close(s) }
    }
    if let Some(p) = socks_port {
        let s2 = sink.clone();
        std::thread::spawn(move || { if let Err(e) = socks(p, s2.clone()) { s2.emit(json!({"event":"socks_failed","error":format!("{e:#}")})) } });
    }
    let until = Instant::now() + Duration::from_secs(hold * 60);
    while Instant::now() < until { std::thread::sleep(Duration::from_secs(30)); }
    t::uninstall();
    client.lab_statemgr().flush().map_err(|e| anyhow::anyhow!("{e}"))?;
    sink.emit(json!({"event":"final","c":t::counters_json()}));
    Ok(())
}
