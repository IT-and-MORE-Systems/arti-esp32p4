use async_trait::async_trait;
use futures::{io::{AsyncRead, AsyncWrite}, future::poll_fn, task::AtomicWaker};
use socket2::{Domain, Protocol, Socket, Type};
use std::{
    collections::VecDeque,
    io::{self, ErrorKind, Read, Write},
    net::{SocketAddr, TcpStream, Shutdown},
    pin::Pin,
    sync::{Arc, Mutex, atomic::{AtomicUsize, Ordering}},
    task::{Context, Poll},
    thread,
    time::Duration,
};
use tor_rtcompat::{NetStreamListener, NetStreamProvider, StreamOps};

const CAPACITY: usize = 4096;
const SLOTS: usize = 6;
const TICK: Duration = Duration::from_millis(5);

#[derive(Clone)]
pub struct Provider {
    #[cfg(any(feature = "held", feature = "linger"))]
    pub(crate) stress: Option<Arc<dyn Fn(TcpStream) -> io::Result<()> + Send + Sync>>,
    endpoint: SocketAddr,
    active: Arc<AtomicUsize>,
    peaks: Arc<QueuePeaks>,
    #[cfg(test)]
    pub(crate) connect_barrier: Option<Arc<dyn Fn() + Send + Sync>>,
}

impl Provider {
    pub fn new(endpoint: SocketAddr) -> Self {
        Self { #[cfg(any(feature = "held", feature = "linger"))] stress: None, endpoint, active: Arc::default(), peaks: Arc::default(), #[cfg(test)] connect_barrier: None }
    }
    pub fn queue_peaks(&self) -> (usize, usize) {
        (self.peaks.rx.load(Ordering::Relaxed), self.peaks.tx.load(Ordering::Relaxed))
    }
    pub fn active(&self) -> usize { self.active.load(Ordering::Acquire) }
}

// Each admitted operation has its own allocation until the last worker reference
// drops. The allocation identity is the generation, independent of OS fd reuse.
#[derive(Default)]
struct State {
    connected: bool,
    cancelled: bool,
    eof: bool,
    closing: bool,
    closed: bool,
    error: Option<ErrorKind>,
    rx: VecDeque<u8>,
    tx: VecDeque<u8>,
}

#[derive(Default)]
struct QueuePeaks {
    rx: AtomicUsize,
    tx: AtomicUsize,
}

#[derive(Default)]
struct Shared {
    peaks: Arc<QueuePeaks>,
    state: Mutex<State>,
    reader: AtomicWaker,
    writer: AtomicWaker,
}
impl Shared {
    fn wake(&self) { self.reader.wake(); self.writer.wake(); }
}
pub struct Stream(Arc<Shared>);
impl Drop for Stream {
    fn drop(&mut self) { self.0.state.lock().unwrap().cancelled = true; }
}
impl StreamOps for Stream {}
impl AsyncRead for Stream {
    fn poll_read(self: Pin<&mut Self>, cx: &mut Context<'_>, out: &mut [u8]) -> Poll<io::Result<usize>> {
        self.0.reader.register(cx.waker());
        let mut s = self.0.state.lock().unwrap();
        if out.is_empty() || !s.rx.is_empty() { return Poll::Ready(s.rx.read(out)); }
        if let Some(e) = s.error { return Poll::Ready(Err(e.into())); }
        if s.eof { return Poll::Ready(Ok(0)); }
        Poll::Pending
    }
}
impl AsyncWrite for Stream {
    fn poll_write(self: Pin<&mut Self>, cx: &mut Context<'_>, data: &[u8]) -> Poll<io::Result<usize>> {
        self.0.writer.register(cx.waker());
        let mut s = self.0.state.lock().unwrap();
        if let Some(e) = s.error { return Poll::Ready(Err(e.into())); }
        if s.closing { return Poll::Ready(Err(ErrorKind::BrokenPipe.into())); }
        let count = data.len().min(CAPACITY - s.tx.len());
        if count == 0 && !data.is_empty() { return Poll::Pending; }
        s.tx.extend(&data[..count]);
        self.0.peaks.tx.fetch_max(s.tx.len(), Ordering::Relaxed);
        Poll::Ready(Ok(count))
    }
    fn poll_flush(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        self.0.writer.register(cx.waker());
        let s = self.0.state.lock().unwrap();
        if let Some(e) = s.error { return Poll::Ready(Err(e.into())); }
        if s.tx.is_empty() { Poll::Ready(Ok(())) } else { Poll::Pending }
    }
    fn poll_close(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        self.0.writer.register(cx.waker());
        let mut s = self.0.state.lock().unwrap();
        s.closing = true;
        if let Some(e) = s.error { return Poll::Ready(Err(e.into())); }
        if s.closed { Poll::Ready(Ok(())) } else { Poll::Pending }
    }
}

fn service(shared: &Shared, endpoint: SocketAddr,
           #[cfg(test)] barrier: Option<Arc<dyn Fn() + Send + Sync>>,
           #[cfg(any(feature = "held", feature = "linger"))] stress: Option<Arc<dyn Fn(TcpStream) -> io::Result<()> + Send + Sync>>) -> io::Result<()> {
    let socket = Socket::new(Domain::IPV4, Type::STREAM, Some(Protocol::TCP))?;
    #[cfg(test)]
    if let Some(hold) = barrier { hold(); }
    socket.connect_timeout(&endpoint.into(), Duration::from_secs(8))?;
    if let Some(e) = socket.take_error()? { return Err(e); }
    socket.set_nonblocking(true)?;
    let mut socket = TcpStream::from(socket);
    #[cfg(any(feature = "held", feature = "linger"))]
    if let Some(run) = stress { return run(socket); }
    shared.state.lock().unwrap().connected = true;
    shared.writer.wake();
    let mut scratch = [0; 1024];
    loop {
        let (space, bytes, half_close) = {
            let s = shared.state.lock().unwrap();
            if s.cancelled { return Ok(()); }
            let bytes = s.tx.len().min(scratch.len());
            for (dest, src) in scratch.iter_mut().zip(&s.tx) { *dest = *src; }
            (if s.eof { 0 } else { CAPACITY - s.rx.len() }, bytes, s.closing && !s.closed && bytes == 0)
        };
        let mut progress = false;
        if bytes != 0 {
            match socket.write(&scratch[..bytes]) {
                Ok(0) => return Err(ErrorKind::WriteZero.into()),
                Ok(n) => {
                    shared.state.lock().unwrap().tx.drain(..n);
                    shared.writer.wake();
                    progress = true;
                }
                Err(e) if e.kind() == ErrorKind::WouldBlock => {}
                Err(e) => return Err(e),
            }
        }
        if half_close {
            socket.shutdown(Shutdown::Write)?;
            shared.state.lock().unwrap().closed = true;
            shared.writer.wake();
        }
        let room = space.min(scratch.len());
        if room != 0 {
            match socket.read(&mut scratch[..room]) {
                Ok(n) => {
                    let mut s = shared.state.lock().unwrap();
                    s.rx.extend(&scratch[..n]);
                    shared.peaks.rx.fetch_max(s.rx.len(), Ordering::Relaxed);
                    s.eof = n == 0;
                    drop(s);
                    shared.reader.wake();
                    progress = true;
                }
                Err(e) if e.kind() == ErrorKind::WouldBlock => {}
                Err(e) => return Err(e),
            }
        }
        if !progress { thread::sleep(TICK); }
    }
}

pub enum Listener {}
impl NetStreamListener for Listener {
    type Stream = Stream;
    type Incoming = futures::stream::Empty<io::Result<(Stream, SocketAddr)>>;
    fn incoming(self) -> Self::Incoming { match self {} }
    fn local_addr(&self) -> io::Result<SocketAddr> { match *self {} }
}
#[async_trait]
impl NetStreamProvider for Provider {
    type ConnectOptions = ();
    type ListenOptions = ();
    type Stream = Stream;
    type Listener = Listener;
    async fn listen(&self, _: &SocketAddr, _: &()) -> io::Result<Listener> {
        Err(ErrorKind::PermissionDenied.into())
    }
    async fn connect(&self, addr: &SocketAddr, _: &()) -> io::Result<Stream> {
        if *addr != self.endpoint || !addr.is_ipv4() { return Err(ErrorKind::PermissionDenied.into()); }
        self.active.try_update(Ordering::AcqRel, Ordering::Acquire, |n| (n < SLOTS).then_some(n + 1))
            .map_err(|_| io::Error::from(ErrorKind::WouldBlock))?;
        let active = self.active.clone();
        let stream = Stream(Arc::new(Shared { peaks: self.peaks.clone(), ..Default::default() }));
        let worker = stream.0.clone();
        let endpoint = *addr;
        #[cfg(test)]
        let barrier = self.connect_barrier.clone();
        #[cfg(any(feature = "held", feature = "linger"))]
        let stress = self.stress.clone();
        let result = thread::Builder::new().name("network-io".into()).stack_size(12 * 1024).spawn(move || {
            // service owns the descriptor through physical close, including slow lwIP teardown.
            if let Err(e) = service(&worker, endpoint, #[cfg(test)] barrier, #[cfg(any(feature = "held", feature = "linger"))] stress) {
                worker.state.lock().unwrap().error = Some(e.kind());
                worker.wake();
            }
            drop(worker);
            active.fetch_sub(1, Ordering::Release);
        });
        if let Err(e) = result { self.active.fetch_sub(1, Ordering::Release); return Err(e); }
        poll_fn(|cx| {
            stream.0.writer.register(cx.waker());
            let s = stream.0.state.lock().unwrap();
            if let Some(e) = s.error { return Poll::Ready(Err(io::Error::from(e))); }
            if s.connected { Poll::Ready(Ok(())) } else { Poll::Pending }
        }).await?;
        Ok(stream)
    }
}


#[cfg(test)]
mod tests {
    use super::*;
    use crate::cancel::Cancellation;
    use futures::AsyncReadExt;
    use std::{net::TcpListener, sync::mpsc, time::Instant};

    #[tokio::test]
    async fn cancellation_precedes_physical_retirement() {
        for hold_connect in [true, false] {
            let listener = TcpListener::bind(("127.0.0.1",0)).unwrap();
            let addr = listener.local_addr().unwrap();
            let mut provider = Provider::new(addr);
            let (entered, pending) = mpsc::channel();
            let (release, proceed) = mpsc::channel();
            if hold_connect {
                let proceed = Mutex::new(proceed);
                let entered = entered.clone();
                provider.connect_barrier = Some(Arc::new(move || {
                    entered.send(()).unwrap();
                    proceed.lock().unwrap().recv_timeout(Duration::from_secs(2)).unwrap();
                }));
            }
            let token = Cancellation::default();
            let control = token.clone();
            let cancel = thread::spawn(move || {
                pending.recv_timeout(Duration::from_secs(2)).unwrap();
                let due = Instant::now() + Duration::from_millis(10);
                thread::sleep(due.saturating_duration_since(Instant::now()));
                let call = Instant::now();
                assert!(control.cancel());
                (due,call)
            });
            let work = async {
                let mut stream = provider.connect(&addr,&()).await.unwrap();
                if !hold_connect { entered.send(()).unwrap(); }
                let mut b = [0];
                stream.read_exact(&mut b).await.unwrap();
            };
            tokio::select! {
                _ = token.cancelled() => {},
                _ = work => panic!("late completion"),
            }
            let terminal = Instant::now();
            let (due,call) = cancel.join().unwrap();
            assert!(terminal-due < Duration::from_millis(500) && !token.publish());
            if hold_connect {
                assert_eq!(provider.active(),1);
                release.send(()).unwrap();
            }
            while provider.active() > 0 {
                assert!(terminal.elapsed() < Duration::from_secs(2));
                tokio::time::sleep(Duration::from_millis(1)).await;
            }
            println!("held connect={hold_connect} due-to-result={:?} call-to-result={:?} retirement-after-result={:?}",
                     terminal-due,terminal-call,terminal.elapsed());
        }
    }
}
