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
//! * #172: exits are allowed (a relay without an onion address is reached by
//!   its name). `set_exits(false)` refuses every later exit open at once with
//!   ERR_UNREACHABLE; open streams are not cut, onion opens are not affected. An
//!   image built with SGTOR_EXIT_OFF is onion only and stays it. The lab's limits
//!   of #094 (attempts per 10 minutes, all exits off after two that did not
//!   answer) are gone: one relay that is down never cuts off the others.
//! * #172: between two tries the open looks at a stop and at that switch.
//!   No row names a host, an address or a port.
use super::tokens::TokenMap;
use super::transport::{self as t, Connected, Connector, Target};
use arti_client::{DataStream, ErrorKind, HasKind, StreamPrefs, TorClient};
use futures::future::BoxFuture;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering::Relaxed};
use tor_rtcompat::Runtime;

/// Attempts per open for exit-side failures (C tor: `MAX_RESOLVE_FAILURES`).
pub const EXIT_TRIES: u32 = 3;

/// #172: exits switched off on request (in static memory: usable before a start).
static EXITS_ASKED_OFF: AtomicBool = AtomicBool::new(false);
/// Counts of the exit path since boot: tries, failed tries, opens refused while off.
static EXIT_COUNTS: [AtomicU32; 3] = [const { AtomicU32::new(0) }; 3];
/// The image is onion only.
const EXIT_OFF_BUILD: bool = option_env!("SGTOR_EXIT_OFF").is_some();

/// #172: allow or refuse exit opens from now on (`simplego_tor_set_exits`).
pub fn set_exits(on: bool) { EXITS_ASKED_OFF.store(!on, Relaxed); }

#[unsafe(no_mangle)]
pub extern "C" fn sgtor_set_exits(on: bool) { set_exits(on) }

/// #096: the exit path's state for simplego_tor_status.h (sg_tor_exit_t):
/// 0 on, 1 off by the image, 3 off on request (2, off after a stall, was #094's).
pub fn exit_path_state() -> u8 {
    if EXIT_OFF_BUILD { 1 } else if EXITS_ASKED_OFF.load(Relaxed) { 3 } else { 0 }
}

fn exit_row(tag: &str) -> serde_json::Value {
    let c = |i: usize| EXIT_COUNTS[i].load(Relaxed);
    serde_json::json!({"event":"exit_path","tag":tag,"on":exit_path_state() == 0,"state":exit_path_state(),
                       "tries":c(0),"failed":c(1),"refused_off":c(2)})
}

/// #094 lab console: 0 status, 1 on, 2 off; emits an `exit_path` row.
#[cfg(feature = "lab")]
pub fn exit_path_cmd(cmd: i32) {
    if cmd == 1 || cmd == 2 { set_exits(cmd == 1); }
    t::emit(exit_row(["status", "on", "off"].get(cmd as usize).copied().unwrap_or("status")));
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
pub fn exit_retriable(e: &impl HasKind) -> bool {
    use ErrorKind as K;
    matches!(e.kind(), K::ExitTimeout | K::RemoteNetworkTimeout | K::RemoteNetworkFailed | K::RemoteHostResolutionFailed)
}

/// Map an Arti error to a transport result. A timeout or a failure on the way from
/// the exit to the relay is ERR_IO (connection failed): `SG_STREAM_TIMEOUT` says that
/// the caller's own time has passed, and only `transport::open` says so.
pub fn code_of(e: &impl HasKind) -> i32 {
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

/// One open: `one` makes a try with an isolation token. An onion open is tried once
/// (Arti's own onion client tries again inside); an exit open up to [`EXIT_TRIES`]
/// times, each on a new circuit. The caller's time ends it from outside (`transport::open`
/// drops it), and so does a stop; between two tries both switches are looked at here.
pub async fn tries<T, E, F>(onion: bool, tokens: &TokenMap, group: u64, stopped: &(dyn Fn() -> bool + Sync),
                            mut one: impl FnMut(arti_client::IsolationToken) -> F) -> Result<T, i32>
where E: HasKind, F: Future<Output = Result<T, E>> {
    let mut token = tokens.token(group);
    let mut attempt = 1;
    loop {
        if stopped() { return Err(t::CANCELLED); }
        if !onion {
            if exit_path_state() != 0 {
                EXIT_COUNTS[2].fetch_add(1, Relaxed);
                t::emit(exit_row("refused_off"));
                return Err(t::ERR_UNREACHABLE);
            }
            EXIT_COUNTS[0].fetch_add(1, Relaxed);
        }
        match one(token).await {
            Ok(s) => return Ok(s),
            Err(e) => {
                if !onion { EXIT_COUNTS[1].fetch_add(1, Relaxed); }
                let retry = !onion && exit_retriable(&e) && attempt < EXIT_TRIES;
                // The kind only: Arti's error texts can name the target.
                t::emit(serde_json::json!({"event":"arti_error","kind":e.kind().to_string(),"rc":code_of(&e),
                                           "attempt":attempt,"retry":retry}));
                if !retry { return Err(code_of(&e)); }
                token = tokens.renew(group);
                attempt += 1;
            }
        }
    }
}

/// #175: the steps of an onion open for its row: per step [tries, ms, of that waiting for a
/// circuit (ms)]; `at`: the step that runs (or failed) and since when. A connection made
/// before this open began is `joined` (still being made) or `reused`. No names, no numbers
/// that stand for a relay.
pub fn steps_json(run: Option<arti_client::lab_observe::hs::Run>, start: std::time::Instant, now: std::time::Instant) -> serde_json::Value {
    use arti_client::lab_observe::hs::STEPS;
    use serde_json::json;
    let ms = |a: std::time::Instant| now.saturating_duration_since(a).as_millis() as u64;
    let Some((r, begun)) = run.and_then(|r| r.begun.map(|b| (r, b))) else { return json!({"at":"before the first step","at_ms":ms(start)}) };
    if begun < start && r.ended.is_some_and(|(t, _)| t <= start) {
        return json!({"reused":true,"at":"stream","at_ms":ms(start)});
    }
    let mut v = json!({"joined":begun < start});
    for (name, s) in STEPS.iter().zip(&r.steps) {
        let mut took = s.ms;
        // The step that runs has not been added yet.
        if let (None, Some((k, t))) = (r.ended, r.at) { if STEPS[usize::from(k)] == *name && s.tries > 0 && !done(&r, k) { took = took.saturating_add(ms(t) as u32); } }
        v[*name] = json!([s.tries, took, s.circ_ms.saturating_add(match (r.ended, r.circ, r.at) {
            (None, Some(c), Some((k, _))) if STEPS[usize::from(k)] == *name => ms(c) as u32, _ => 0 })]);
    }
    let (at, since) = match (r.ended, r.circ, r.at) {
        (Some((t, true)), _, _) => ("stream".to_string(), t),
        (None, Some(c), Some((k, _))) => (format!("circuit for {}", STEPS[usize::from(k)]), c),
        (_, _, Some((k, t))) => (STEPS[usize::from(k)].to_string(), t),
        _ => ("before the first step".to_string(), begun),
    };
    v["at"] = json!(at);
    v["at_ms"] = json!(ms(since));
    v
}
/// Whether the last try of step `k` has ended (nothing runs until the next step begins).
fn done(r: &arti_client::lab_observe::hs::Run, k: u8) -> bool { r.steps[usize::from(k)].ended == r.steps[usize::from(k)].tries }

impl<R: Runtime> Connector for ArtiConnector<R> {
    fn connect(&self, target: Target, port: u16, group: u64) -> BoxFuture<'static, Result<Connected, i32>> {
        self.connect_counted(target, port, group, Arc::default())
    }
    fn steps(&self, target: &Target, group: u64) -> Option<t::Steps> {
        let Target::Onion(host) = target else { return None };
        let hs: arti_client::lab_observe::hs::HsId = host.parse().ok()?;
        let tokens = self.tokens.clone();
        Some(Box::new(move |start| {
            let run = arti_client::lab_observe::hs::run_of(&hs, &format!("{:?}", tokens.token(group)));
            steps_json(run, start, std::time::Instant::now())
        }))
    }
    fn connect_counted(&self, target: Target, port: u16, group: u64, count: Arc<std::sync::atomic::AtomicUsize>) -> BoxFuture<'static, Result<Connected, i32>> {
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
            let stopped = arti_client::lab_observe::prof::cancel::is_set;
            tries(onion, &tokens, group, &stopped, |token| {
                count.fetch_add(1, Relaxed);
                let (client, host) = (&client, host.as_str());
                async move {
                    let mut prefs = StreamPrefs::new();
                    prefs.set_isolation(token);
                    prefs.connect_to_onion_services(arti_client::config::BoolOrAuto::Explicit(onion));
                    let s = client.connect_with_prefs((host, port), &prefs).await?;
                    let circuit = circuit_of(&s);
                    Ok::<_, arti_client::Error>(Connected { stream: Box::new(s), circuit })
                }
            }).await
        })
    }
}
