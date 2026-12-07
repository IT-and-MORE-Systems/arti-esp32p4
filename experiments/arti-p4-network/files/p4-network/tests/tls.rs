#![cfg(feature = "channel")]
use futures::{AsyncReadExt, AsyncWriteExt};
use futures_rustls::rustls::{self, pki_types::{CertificateDer, PrivateKeyDer}};
use p4_network::stream::Provider;
use std::{io::{Read, Write}, net::TcpListener, sync::{Arc, Once}, thread};
use tor_rtcompat::{NetStreamProvider, TlsProvider, tls::{CertifiedConn, RustlsProvider, TlsConnector}};

fn controlled(version: &'static rustls::SupportedProtocolVersion) {
    install();
    let path = std::path::PathBuf::from(std::env::var_os("SG52_FIXTURE").unwrap());
    let cert = CertificateDer::from(std::fs::read(path.join("cert.der")).unwrap());
    let key = PrivateKeyDer::try_from(std::fs::read(path.join("key.der")).unwrap()).unwrap();
    let config = rustls::ServerConfig::builder_with_protocol_versions(&[version])
        .with_no_client_auth().with_single_cert(vec![cert.clone()], key).unwrap();
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let addr = listener.local_addr().unwrap();
    let server = thread::spawn(move || {
        let (socket, _) = listener.accept().unwrap();
        let conn = rustls::ServerConnection::new(Arc::new(config)).unwrap();
        let mut server = rustls::StreamOwned::new(conn, socket);
        let mut byte = [0];
        server.read_exact(&mut byte).unwrap();
        server.write_all(&byte).unwrap();
        server.flush().unwrap();
        server.conn.export_keying_material([0;32], b"EXPORTER-sg52", Some(b"fixture")).unwrap()
    });
    let runtime = tokio::runtime::Builder::new_current_thread().enable_time().build().unwrap();
    let client = runtime.block_on(async {
        let tcp = Provider::new(addr).connect(&addr, &()).await.unwrap();
        let mut tls = RustlsProvider::default().tls_connector().negotiate_unvalidated(tcp, "fixture.invalid").await.unwrap();
        assert_eq!(tls.get_ref().1.protocol_version(), Some(version.version));
        assert!(tls.peer_certificate().unwrap().unwrap().as_ref() == cert.as_ref());
        assert!(tls.own_certificate().unwrap().is_none());
        tls.write_all(b"x").await.unwrap();
        tls.flush().await.unwrap();
        let mut byte = [0];
        tls.read_exact(&mut byte).await.unwrap();
        assert_eq!(&byte, b"x");
        tls.export_keying_material(32, b"EXPORTER-sg52", Some(b"fixture")).unwrap()
    });
    // Avoid assertion diagnostics containing exported bytes.
    assert!(client.as_slice() == server.join().unwrap());
}

#[test]
fn tls12() { controlled(&rustls::version::TLS12); }
#[test]
fn tls13() { controlled(&rustls::version::TLS13); }


fn install() {
    static INIT: Once = Once::new();
    INIT.call_once(|| rustls::crypto::ring::default_provider().install_default().unwrap());
}

fn rejected(malformed: bool) {
    install();
    let path = std::path::PathBuf::from(std::env::var_os("SG52_FIXTURE").unwrap());
    let cert = CertificateDer::from(if malformed { vec![1, 2, 3] } else { std::fs::read(path.join("cert.der")).unwrap() });
    let key = PrivateKeyDer::try_from(std::fs::read(path.join("other.der")).unwrap()).unwrap();
    let signing = rustls::crypto::ring::sign::any_supported_type(&key).unwrap();
    let resolver = rustls::sign::SingleCertAndKey::from(rustls::sign::CertifiedKey::new(vec![cert], signing));
    let config = rustls::ServerConfig::builder().with_no_client_auth().with_cert_resolver(Arc::new(resolver));
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let addr = listener.local_addr().unwrap();
    let server = thread::spawn(move || {
        let (mut socket, _) = listener.accept().unwrap();
        socket.set_read_timeout(Some(std::time::Duration::from_secs(3))).unwrap();
        let mut conn = rustls::ServerConnection::new(Arc::new(config)).unwrap();
        let _ = conn.complete_io(&mut socket);
    });
    let rt = tokio::runtime::Builder::new_current_thread().enable_time().build().unwrap();
    let err = rt.block_on(async {
        let tcp = Provider::new(addr).connect(&addr, &()).await.unwrap();
        RustlsProvider::default().tls_connector().negotiate_unvalidated(tcp, "fixture.invalid").await.err().unwrap()
    });
    let expected = if malformed { rustls::CertificateError::BadEncoding } else { rustls::CertificateError::BadSignature };
    assert!(matches!(err.get_ref().and_then(|e| e.downcast_ref::<rustls::Error>()),
        Some(rustls::Error::InvalidCertificate(e)) if *e == expected));
    server.join().unwrap();
}

#[test]
fn rejects_malformed_certificate() { rejected(true); }
#[test]
fn rejects_invalid_signature() { rejected(false); }
