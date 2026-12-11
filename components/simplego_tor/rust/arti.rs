//! The Arti connector of the SimpleGo Tor transport (see `transport.rs`).
//!
//! * `Target::Onion` goes to Arti's onion-service client
//!   (`connect_to_onion_services` explicitly on).
//! * `Target::Exit` (a DNS name or an IPv4 literal) goes to an exit as text;
//!   onion connections are explicitly off for it. Arti does not resolve the
//!   name locally, and the runtime has no resolver at all.
//! * Every isolation group gets its own `IsolationToken`: streams of
//!   different groups never share a circuit. Arti's other rules (path
//!   selection, Guards, vanguards-lite, padding, local-address refusal) are
//!   used as they are.
//! * An exit that cannot reach the target (timeout, network failure or a
//!   failed lookup at the exit) is retried on a new circuit, at most
//!   `EXIT_TRIES` attempts in all, within the caller's timeout. This is what
//!   C tor does for a stream that ends before it opens
//!   (`connection_ap_process_end_not_open`, three tries). The group keeps the
//!   new token, so later streams of the group avoid the failing exit circuit.
//! * #092: an optional gate runs before every open (the board's clock must
//!   lie inside the verified consensus window); a closed gate is NOT_READY.
//! * #094 lab: every exit attempt (each try counts) passes `ExitPath`: at
//!   most `EXIT_BUDGET` attempts per `EXIT_WINDOW`, refused locally above it
//!   (ERR_IO, so the core backs off). `EXIT_STALL` exit tries in a row that
//!   fail after at least `STALL_MS` (the signature of a TCP handshake that
//!   does not complete at the exit) switch the exit path off at once: no
//!   further try, later exit opens are refused locally (ERR_UNREACHABLE)
//!   until the console turns it on again. Onion opens are not affected. An
//!   image built with SGTOR_EXIT_OFF starts with the exit path off.
use super::tokens::TokenMap;
use super::transport::{self as t, Connected, Connector, Target};
use arti_client::{DataStream, ErrorKind, HasKind, StreamPrefs, TorClient};
use futures::future::BoxFuture;
use std::collections::VecDeque;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tor_rtcompat::Runtime;

/// Attempts per open for exit-side failures (C tor: `MAX_RESOLVE_FAILURES`).
pub const EXIT_TRIES: u32 = 3;

/// #094: exit attempts per window (board and PC together; the PC makes none
/// during a run).
pub const EXIT_BUDGET: usize = 6;
pub const EXIT_WINDOW: Duration = Duration::from_secs(600);
/// #094: failed exit tries in a row, each at least STALL_MS, that mean a stall.
pub const EXIT_STALL: u32 = 2;
/// Arti gives a stream 10 s to open (`connect_timeout`): a stall ends near it.
pub const STALL_MS: u128 = 8_000;

/// #094 lab: the exit path's budget and switch (process-wide).
#[derive(Default)]
struct ExitPath {
    tries: VecDeque<Instant>,
    off: Option<&'static str>,
    fails_in_row: u32,
    total: u64,
    failed: u64,
    refused_budget: u64,
    refused_off: u64,
}

static EXIT: Mutex<Option<ExitPath>> = Mutex::new(None);

fn exit_path<T>(f: impl FnOnce(&mut ExitPath) -> T) -> T {
    let mut g = EXIT.lock().unwrap_or_else(|e| e.into_inner());
    f(g.get_or_insert_with(|| ExitPath {
        // #094 onion-only image: built with SGTOR_EXIT_OFF, the exit path starts off.
        off: option_env!("SGTOR_EXIT_OFF").map(|_| "build"),
        ..ExitPath::default()
    }))
}

impl ExitPath {
    fn used(&mut self, now: Instant) -> usize {
        while self.tries.front().is_some_and(|t| now.duration_since(*t) >= EXIT_WINDOW) {
            self.tries.pop_front();
        }
        self.tries.len()
    }
    fn row(&mut self, tag: &str) -> serde_json::Value {
        let used = self.used(Instant::now());
        serde_json::json!({"event":"exit_path","tag":tag,"on":self.off.is_none(),"reason":self.off,"used":used,
                           "budget":EXIT_BUDGET,"window_s":EXIT_WINDOW.as_secs(),"tries":self.total,"failed":self.failed,
                           "fails_in_row":self.fails_in_row,"refused_budget":self.refused_budget,"refused_off":self.refused_off})
    }
    /// Before an exit try: Ok, or the local refusal.
    fn admit(&mut self) -> Result<usize, i32> {
        let now = Instant::now();
        if self.off.is_some() {
            self.refused_off += 1;
            return Err(t::ERR_UNREACHABLE);
        }
        if self.used(now) >= EXIT_BUDGET {
            self.refused_budget += 1;
            return Err(t::ERR_IO);
        }
        self.tries.push_back(now);
        self.total += 1;
        Ok(self.tries.len())
    }
    /// After an exit try; true if this result switched the path off.
    fn result(&mut self, ok: bool, stall_like: bool) -> bool {
        if ok {
            self.fails_in_row = 0;
            return false;
        }
        self.failed += 1;
        if !stall_like {
            return false;
        }
        self.fails_in_row += 1;
        if self.fails_in_row >= EXIT_STALL && self.off.is_none() {
            self.off = Some("stall");
            return true;
        }
        false
    }
}

/// #094 lab console: 0 status, 1 on, 2 off; emits an `exit_path` row.
pub fn exit_path_cmd(cmd: i32) {
    let row = exit_path(|e| {
        match cmd {
            1 => { e.off = None; e.fails_in_row = 0; }
            2 => { e.off.get_or_insert("asked"); }
            _ => {}
        }
        e.row(["status", "on", "off"].get(cmd as usize).copied().unwrap_or("status"))
    });
    t::emit(row);
}

/// #096: the exit path's state for simplego_tor_status.h (sg_tor_exit_t):
/// 0 on, 1 off by the image, 2 off after a stall, 3 off on request.
pub fn exit_path_state() -> u8 {
    exit_path(|e| match e.off { None => 0, Some("build") => 1, Some("stall") => 2, Some(_) => 3 })
}

/// A check before every open; `Err` holds the reason (no identities).
pub type Gate = Arc<dyn Fn() -> Result<(), String> + Send + Sync>;

pub struct ArtiConnector<R: Runtime> {
    client: Arc<TorClient<R>>,
    tokens: Arc<TokenMap>,
    gate: Option<Gate>,
}

impl<R: Runtime> ArtiConnector<R> {
    pub fn new(client: Arc<TorClient<R>>) -> Arc<Self> {
        Arc::new(Self { client, tokens: Arc::new(TokenMap::default()), gate: None })
    }

    /// #092: with a gate checked before every open.
    pub fn with_gate(client: Arc<TorClient<R>>, gate: Gate) -> Arc<Self> {
        Arc::new(Self { client, tokens: Arc::new(TokenMap::default()), gate: Some(gate) })
    }
}

/// The circuit (tunnel) a stream runs on: a process-local label.
pub fn circuit_of(stream: &DataStream) -> Option<String> {
    use tor_proto::client::stream::ClientStreamCtrl;
    Some(stream.client_stream_ctrl()?.tunnel()?.unique_id().to_string())
}

/// An exit-side failure that another exit may not have.
pub fn exit_retriable(e: &arti_client::Error) -> bool {
    use ErrorKind as K;
    matches!(e.kind(), K::RemoteNetworkTimeout | K::RemoteNetworkFailed | K::RemoteHostResolutionFailed)
}

/// Map an Arti error to a transport result.
pub fn code_of(e: &arti_client::Error) -> i32 {
    use ErrorKind as K;
    match e.kind() {
        K::RemoteHostNotFound | K::RemoteHostResolutionFailed => t::ERR_RESOLVE,
        K::RemoteConnectionRefused | K::ExitPolicyRejected => t::ERR_REFUSED,
        K::OnionServiceNotFound | K::OnionServiceNotRunning | K::OnionServiceConnectionFailed
        | K::OnionServiceProtocolViolation | K::OnionServiceAddressInvalid
        | K::OnionServiceMissingClientAuth | K::OnionServiceWrongClientAuth | K::NoExit | K::NoPath => t::ERR_UNREACHABLE,
        K::BootstrapRequired | K::TorDirectoryUnusable | K::ArtiShuttingDown | K::ReactorShuttingDown => t::NOT_READY,
        K::InvalidStreamTarget | K::ForbiddenStreamTarget | K::BadApiUsage => t::ERR_ARG,
        K::LocalResourceExhausted => t::ERR_NOMEM,
        K::Internal => t::ERR_INTERNAL,
        _ => t::ERR_IO,
    }
}

impl<R: Runtime> Connector for ArtiConnector<R> {
    fn connect(&self, target: Target, port: u16, group: u64) -> BoxFuture<'static, Result<Connected, i32>> {
        if let Some(gate) = &self.gate {
            if let Err(reason) = gate() {
                t::emit(serde_json::json!({"event":"stream_blocked","reason":reason}));
                return Box::pin(async { Err(t::NOT_READY) });
            }
        }
        let client = self.client.clone();
        let tokens = self.tokens.clone();
        let (host, onion) = match target {
            Target::Onion(h) => (h, true),
            Target::Exit(h) => (h, false),
        };
        Box::pin(async move {
            let mut token = tokens.token(group);
            let mut attempt = 1;
            loop {
                if !onion {
                    match exit_path(|e| e.admit()) {
                        Ok(used) => t::emit(serde_json::json!({"event":"exit_try","attempt":attempt,"used":used})),
                        Err(rc) => {
                            t::emit(exit_path(|e| e.row(if rc == t::ERR_IO { "refused_budget" } else { "refused_off" })));
                            return Err(rc);
                        }
                    }
                }
                let began = Instant::now();
                let mut prefs = StreamPrefs::new();
                prefs.set_isolation(token);
                prefs.connect_to_onion_services(arti_client::config::BoolOrAuto::Explicit(onion));
                match client.connect_with_prefs((host.as_str(), port), &prefs).await {
                    Ok(s) => {
                        if !onion { exit_path(|e| e.result(true, false)); }
                        let circuit = circuit_of(&s);
                        return Ok(Connected { stream: Box::new(s), circuit });
                    }
                    Err(e) => {
                        let ms = began.elapsed().as_millis();
                        let stalled = !onion && exit_path(|x| x.result(false, exit_retriable(&e) && ms >= STALL_MS));
                        if stalled {
                            t::emit(exit_path(|x| x.row("stall")));
                        }
                        let retry = !onion && !stalled && exit_retriable(&e) && attempt < EXIT_TRIES;
                        // The kind only: Arti's error texts can name the target.
                        t::emit(serde_json::json!({"event":"arti_error","kind":e.kind().to_string(),"rc":code_of(&e),
                                                   "attempt":attempt,"retry":retry}));
                        if !retry { return Err(code_of(&e)); }
                        token = tokens.renew(group);
                        attempt += 1;
                    }
                }
            }
        })
    }
}
