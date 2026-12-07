use futures::{AsyncReadExt, AsyncWriteExt};
use p4_network::stream::Provider;
use std::{io::{Read, Write, ErrorKind}, net::{SocketAddr, TcpListener}, thread, time::{Duration, Instant}};
use tor_rtcompat::{NetStreamProvider, StreamOps};

#[tokio::test]
async fn fragmented_duplex_and_half_close() {
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let addr = listener.local_addr().unwrap();
    let input = (0..32_000).map(|i| (i % 251) as u8).collect::<Vec<_>>();
    let expected = input.clone();
    let server = thread::spawn(move || {
        let (mut socket, _) = listener.accept().unwrap();
        let mut received = Vec::new();
        socket.read_to_end(&mut received).unwrap();
        assert_eq!(received, expected);
        for chunk in received.chunks(137) { socket.write_all(chunk).unwrap(); }
    });
    let provider = Provider::new(addr);
    let mut s = provider.connect(&addr, &()).await.unwrap();
    assert_eq!(s.set_tcp_notsent_lowat(4096).unwrap_err().kind(), ErrorKind::Unsupported);
    let first = s.write(&input).await.unwrap();
    assert_eq!(first, 4096);
    s.write_all(&input[first..]).await.unwrap();
    s.flush().await.unwrap();
    s.close().await.unwrap();
    let mut out = vec![];
    s.read_to_end(&mut out).await.unwrap();
    assert_eq!(out, input);
    drop(s);
    server.join().unwrap();
    retire(&provider).await;
}

async fn retire(provider: &Provider) {
    tokio::time::timeout(Duration::from_secs(2), async {
        while provider.active() > 0 { tokio::time::sleep(Duration::from_millis(5)).await; }
    }).await.unwrap();
}

#[tokio::test]
async fn cancelling_one_of_six_releases_only_its_slot() {
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let addr = listener.local_addr().unwrap();
    let provider = Provider::new(addr);
    let server = thread::spawn(move || {
        let mut threads = Vec::new();
        for _ in 0..7 {
            let (mut peer, _) = listener.accept().unwrap();
            threads.push(thread::spawn(move || {
                let mut byte = [0];
                if peer.read(&mut byte).unwrap_or(0) == 1 { peer.write_all(&byte).unwrap(); }
            }));
        }
        for handle in threads { handle.join().unwrap(); }
    });
    let mut streams = vec![];
    for _ in 0..6 { streams.push(provider.connect(&addr, &()).await.unwrap()); }
    assert_eq!(provider.connect(&addr, &()).await.err().unwrap().kind(), ErrorKind::WouldBlock);
    let mut slow = streams.pop().unwrap();
    let start = Instant::now();
    let due = Duration::from_millis(30);
    let mut byte = [0];
    assert!(tokio::time::timeout(due, slow.read(&mut byte)).await.is_err());
    let call = Instant::now();
    drop(slow);
    println!("cancel due-to-drop {:?}, call-to-drop {:?}", start.elapsed() - due, call.elapsed());
    assert!(start.elapsed() - due < Duration::from_millis(500));
    for (i, mut s) in streams.into_iter().enumerate() {
        s.write_all(&[i as u8]).await.unwrap();
        s.read_exact(&mut byte).await.unwrap();
        assert_eq!(byte, [i as u8]);
    }
    retire(&provider).await;
    drop(provider.connect(&addr, &()).await.unwrap());
    retire(&provider).await;
    server.join().unwrap();
}

#[tokio::test]
async fn refuse_outside_manifest_and_check_connect_error() {
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let addr = listener.local_addr().unwrap();
    let provider = Provider::new(addr);
    let other = SocketAddr::new(addr.ip(), 0);
    assert_eq!(provider.connect(&other, &()).await.err().unwrap().kind(), ErrorKind::PermissionDenied);
    assert!(provider.listen(&addr, &()).await.is_err());
    assert_eq!(provider.active(), 0);
    drop(listener);
    assert_eq!(provider.connect(&addr, &()).await.err().unwrap().kind(), ErrorKind::ConnectionRefused);
    retire(&provider).await;
}


#[tokio::test]
async fn pressure_drop_and_reset() {
    use futures::poll;
    use socket2::{Domain, Socket, Type};
    use std::{pin::pin, sync::mpsc};
    let bind = Socket::new(Domain::IPV4, Type::STREAM, None).unwrap();
    bind.set_recv_buffer_size(2048).unwrap();
    bind.bind(&SocketAddr::from(([127,0,0,1],0)).into()).unwrap();
    bind.listen(8).unwrap();
    let listener: TcpListener = bind.into();
    let addr = listener.local_addr().unwrap();
    let provider = Provider::new(addr);
    let (release, stalled) = mpsc::channel();
    let server = thread::spawn(move || {
        let (first, _) = listener.accept().unwrap();
        drop(first);
        let (slow, _) = listener.accept().unwrap();
        let (mut fast, _) = listener.accept().unwrap();
        fast.write_all(b"y").unwrap();
        stalled.recv_timeout(Duration::from_secs(8)).unwrap();
        let reset = Socket::from(slow);
        reset.set_linger(Some(Duration::ZERO)).unwrap();
    });
    {
        let mut attempt = pin!(provider.connect(&addr,&()));
        // First poll gives ownership to the worker before cancellation.
        let _ = poll!(attempt.as_mut());
    }
    retire(&provider).await;
    let mut slow = provider.connect(&addr,&()).await.unwrap();
    let mut fast = provider.connect(&addr,&()).await.unwrap();
    let chunk = [7;4096];
    let mut accepted = 0usize;
    tokio::time::timeout(Duration::from_millis(300), async {
        loop { accepted += slow.write(&chunk).await.unwrap(); }
    }).await.unwrap_err();
    assert!(accepted >= 4096);
    let mut byte = [0];
    tokio::time::timeout(Duration::from_millis(500), fast.read_exact(&mut byte)).await.unwrap().unwrap();
    assert_eq!(byte,[b'y']);
    let (rx, tx) = provider.queue_peaks();
    assert!((1..=4096).contains(&rx));
    assert_eq!(tx, 4096);
    println!("queue peak bytes under pressure rx={rx} tx={tx}");
    release.send(()).unwrap();
    assert!(tokio::time::timeout(Duration::from_secs(3), slow.read(&mut byte)).await.unwrap().is_err());
    drop((slow,fast));
    retire(&provider).await;
    server.join().unwrap();
}
