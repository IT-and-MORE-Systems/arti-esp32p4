use super::{Admission, event, stream};
use futures_rustls::rustls;
use safelog::MaybeSensitive;
use std::{fmt, net::SocketAddr, sync::Arc, time::{Instant, UNIX_EPOCH}};
use tor_linkspec::{HasChanMethod, OwnedChanTarget};
use tor_proto::memquota::{ChannelAccount, SpecificAccount};
use tor_rtcompat::{TlsProvider, tls::{CertifiedConn, RustlsProvider, TlsConnector}, tokio::OfflineRuntime};

pub(super) struct TlsClock(pub(super) Admission);
impl fmt::Debug for TlsClock {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result { out.write_str("platform UTC") }
}
impl rustls::time_provider::TimeProvider for TlsClock {
    fn current_time(&self) -> Option<rustls::pki_types::UnixTime> {
        Some(rustls::pki_types::UnixTime::since_unix_epoch(self.0.now().ok()?.duration_since(UNIX_EPOCH).ok()?))
    }
}

pub(super) async fn authenticate(stream: stream::Stream, endpoint: SocketAddr, record: &[u8; 58],
    gate: &Admission, rt: &OfflineRuntime, mode: u32) -> Result<(), i32> {
    init_provider()?;
    let provider = RustlsProvider::with_time_provider(Arc::new(TlsClock(gate.clone())));
    let name = tor_basic_utils::rand_hostname::random_hostname(&mut rand::rng());
    let start = Instant::now();
    #[cfg(target_os = "espidf")]
    unsafe extern "C" { fn platform_entropy_calls() -> u32; }
    #[cfg(target_os = "espidf")]
    let seeds = unsafe { platform_entropy_calls() };
    let tls = provider.tls_connector().negotiate_unvalidated(stream, &name).await.map_err(|_| 36)?;
    gate.now()?;
    #[cfg(target_os = "espidf")]
    event(c"tls_rng_calls", i64::from(unsafe { platform_entropy_calls() } - seeds));
    event(c"tls_us", start.elapsed().as_micros() as i64);
    let session = tls.get_ref().1;
    event(c"tls_version", u16::from(session.protocol_version().ok_or(36)?) as i64);
    event(c"cipher", u16::from(session.negotiated_cipher_suite().ok_or(36)?.suite()) as i64);
    event(c"group", u16::from(session.negotiated_key_exchange_group().ok_or(36)?.name()) as i64);
    #[cfg(all(feature = "fault", target_os = "espidf"))]
    if mode == 3 {
        unsafe extern "C" { fn platform_arm_stuck_source(); }
        use ring::rand::{SecureRandom, SystemRandom};
        event(c"post_kx_fault_armed", 1);
        unsafe { platform_arm_stuck_source() };
        let mut probe = [0; 64];
        // Initiate a fresh ring request after a full TLS key exchange.
        let _ = SystemRandom::new().fill(&mut probe);
        return Err(46);
    }
    let der = tls.peer_certificate().map_err(|_| 37)?.ok_or(37)?.into_owned();
    event(c"tls_certificate", 1);
    let mut ed: [u8; 32] = record[6..38].try_into().unwrap();
    if mode == 1 { ed[0] ^= 1; }
    let rsa: [u8; 20] = record[38..].try_into().unwrap();
    let target = OwnedChanTarget::builder().addrs(vec![endpoint]).ed_identity(ed.into())
        .rsa_identity(rsa.into()).build().map_err(|_| 38)?;
    let mut builder = tor_proto::ClientChannelBuilder::new();
    builder.set_declared_method(target.chan_method());
    let start = Instant::now();
    if mode == 5 {
        // Queue the local station loss off the scheduler. No malformed link cells.
        request_loss()?;
        event(c"pending_loss_requested", 1);
    }
    // Arti uses this observation for skew. Its certificate checks use live owner UTC below.
    let admitted_at = gate.now()?;
    let pending = builder.launch(tls, rt.clone(), ChannelAccount::new_noop())
        .connect_observed(|| gate.clock.snapshot().utc.unwrap_or(admitted_at), |stage| event(c"link_progress", stage.into())).await.map_err(|_| 39)?;
    let verified = match pending.verify(&target, &der, Some(gate.now()?)) {
        Err(tor_proto::Error::HandshakeProto(s)) if mode == 1 && s.starts_with("Identity ") && s.contains(" does not match target ") => {
            gate.now()?;
            event(c"identity_rejected", 1);
            return Ok(());
        }
        other => other.map_err(|_| 40)?,
    };
    if mode == 1 { return Err(41); }
    event(c"certs_verified", 1);
    let expiry = verified.expiry();
    let version = verified.link_protocol();
    let (chan, reactor) = verified.finish(MaybeSensitive::sensitive(endpoint.into())).await.map_err(|_| 42)?;
    gate.publish(expiry)?;

    event(c"link_version", i64::from(version));
    event(c"CHANNEL_AUTHENTICATED", start.elapsed().as_micros() as i64);
    let shutdown = async {
        tokio::task::yield_now().await;
        if mode == 4 {
            request_loss()?;
            event(c"channel_loss_requested", 1);
            while gate.now().is_ok() { tokio::time::sleep(std::time::Duration::from_millis(5)).await; }
        }
        chan.terminate();
        Ok::<(), i32>(())
    };
    let (result, stop) = tokio::join!(reactor.run(), shutdown);
    stop?;
    gate.now()?;
    result.map_err(|_| 45)?;
    Ok(())
}


fn request_loss() -> Result<(), i32> {
    #[cfg(target_os = "espidf")]
    {
        unsafe extern "C" { fn network_request_loss() -> i32; }
        if unsafe { network_request_loss() } == 0 { return Ok(()); }
    }
    Err(56)
}

pub(super) fn init_provider() -> Result<(), i32> {
    static INSTALLED: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    if !*INSTALLED.get_or_init(|| rustls::crypto::ring::default_provider().install_default().is_ok()) { return Err(35); }
    Ok(())
}
