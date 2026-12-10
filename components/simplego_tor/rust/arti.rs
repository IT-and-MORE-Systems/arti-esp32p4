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
use super::tokens::TokenMap;
use super::transport::{self as t, Connected, Connector, Target};
use arti_client::{DataStream, ErrorKind, HasKind, StreamPrefs, TorClient};
use futures::future::BoxFuture;
use std::sync::Arc;
use tor_rtcompat::Runtime;

/// Attempts per open for exit-side failures (C tor: `MAX_RESOLVE_FAILURES`).
pub const EXIT_TRIES: u32 = 3;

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
                let mut prefs = StreamPrefs::new();
                prefs.set_isolation(token);
                prefs.connect_to_onion_services(arti_client::config::BoolOrAuto::Explicit(onion));
                match client.connect_with_prefs((host.as_str(), port), &prefs).await {
                    Ok(s) => {
                        let circuit = circuit_of(&s);
                        return Ok(Connected { stream: Box::new(s), circuit });
                    }
                    Err(e) => {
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
        })
    }
}
