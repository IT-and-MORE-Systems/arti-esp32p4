//! #181: what the fuzz targets share.
use std::alloc::{GlobalAlloc, Layout, System};
use std::io::{self, BufRead, Read};
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};

struct Counting;
static LIVE: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);
static BIG: AtomicUsize = AtomicUsize::new(0);
// SAFETY: the system's allocator (the address sanitizer's), counted.
unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        let now = LIVE.fetch_add(l.size(), Relaxed).wrapping_add(l.size());
        PEAK.fetch_max(now, Relaxed);
        BIG.fetch_max(l.size(), Relaxed);
        unsafe { System.alloc(l) }
    }
    unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
        LIVE.fetch_sub(l.size(), Relaxed);
        unsafe { System.dealloc(p, l) }
    }
}
#[global_allocator]
static HEAP: Counting = Counting;

/// `f`'s result; it fails if one request passes `one` bytes, or all of them together `all`.
/// (libFuzzer runs one input at a time; helper threads of `f` count as `f`.)
pub fn within<T>(what: &str, one: usize, all: usize, f: impl FnOnce() -> T) -> T {
    let at = LIVE.load(Relaxed);
    PEAK.store(at, Relaxed);
    BIG.store(0, Relaxed);
    let r = f();
    let (peak, big) = (PEAK.load(Relaxed).saturating_sub(at), BIG.load(Relaxed));
    assert!(big <= one, "{what}: one request of {big} bytes (limit {one})");
    assert!(peak <= all, "{what}: {peak} bytes at once (limit {all})");
    r
}

/// Numbers from the fuzzer's input; zeros at its end.
pub struct Src<'a>(pub &'a [u8]);
impl<'a> Src<'a> {
    pub fn u8(&mut self) -> u8 { self.take(1).first().copied().unwrap_or(0) }
    pub fn u16(&mut self) -> usize { usize::from(self.u8()) << 8 | usize::from(self.u8()) }
    pub fn below(&mut self, n: usize) -> usize { if n <= 256 { usize::from(self.u8()) % n.max(1) } else { (self.u16() << 8 | usize::from(self.u8())) % n } }
    pub fn u64(&mut self) -> u64 { (0..8).fold(0, |a, _| a << 8 | u64::from(self.u8())) }
    pub fn take(&mut self, n: usize) -> &'a [u8] {
        let (a, b) = self.0.split_at(n.min(self.0.len()));
        self.0 = b;
        a
    }
    pub fn done(&self) -> bool { self.0.is_empty() }
}

/// A reader that hands out `data` in pieces of varying size (at least 1, at most `most`).
pub struct Pieces<'a> { data: &'a [u8], most: usize, x: u32, now: usize }
impl<'a> Pieces<'a> {
    pub fn new(data: &'a [u8], most: usize) -> Self { Pieces { data, most: most.max(1), x: 0x9e37_79b9, now: 0 } }
}
impl BufRead for Pieces<'_> {
    fn fill_buf(&mut self) -> io::Result<&[u8]> {
        if self.now == 0 {
            self.x ^= self.x << 13; self.x ^= self.x >> 17; self.x ^= self.x << 5;
            self.now = (1 + self.x as usize % self.most).min(self.data.len());
        }
        Ok(&self.data[..self.now])
    }
    fn consume(&mut self, n: usize) { self.data = &self.data[n..]; self.now -= n; }
}
impl Read for Pieces<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        let b = self.fill_buf()?;
        let n = b.len().min(out.len());
        out[..n].copy_from_slice(&b[..n]);
        self.consume(n);
        Ok(n)
    }
}

/// A text with near and far repeats, as the input says (at most `max` bytes).
pub fn text(s: &mut Src<'_>, max: usize) -> Vec<u8> {
    const LINES: [&[u8]; 6] = [b"r made AAAAAAAAAAAAAAAAAAAAAAAAAAA 2030-01-01 00:00:00 192.0.2.1 9001 0\n", b"s Fast Running Valid\n", b"w Bandwidth=1\n",
        b"pr Link=1-5 Relay=1-4\n", b"onion-key\n", b"\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0"];
    let mut t: Vec<u8> = Vec::new();
    let mut x = 1u64;
    while !s.done() && t.len() < max {
        match s.u8() % 5 {
            0 => { let n = s.below(64); t.extend_from_slice(s.take(n)) }
            1 => { let (k, n) = (s.below(6), 1 + s.below(200)); for _ in 0..n { t.extend_from_slice(LINES[k]) } }
            2 => { x = x.wrapping_add(s.u64()) | 1; for _ in 0..1 + s.below(4096) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; t.push(x as u8) } }
            3 if !t.is_empty() => { let (back, n) = (1 + s.below(1 << 24) % t.len(), 3 + s.below(70_000)); for _ in 0..n { t.push(t[t.len() - back]) } }
            _ => { let n = s.below(100_000); let l = t.len(); t.resize(l + n, b'x') }
        }
    }
    t.truncate(max);
    t
}

/// Changes a few bytes of `z`, or cuts it, as the input says.
pub fn damage(z: &mut Vec<u8>, s: &mut Src<'_>) {
    for _ in 0..s.below(4) {
        if z.is_empty() { return; }
        let at = s.below(1 << 24) % z.len();
        match s.u8() % 4 {
            0 => z[at] ^= 1 << (s.u8() % 8),
            1 => z[at] = s.u8(),
            2 => z.truncate(at),
            _ => { let n = s.below(16); let b = s.take(n).to_vec(); z.splice(at..at, b); }
        }
    }
}

/// `reader` to its end, at most `max` bytes: the text, or whether it was too long.
pub fn all(mut reader: impl Read, max: usize) -> Result<Vec<u8>, bool> {
    let mut out = Vec::new();
    let mut buf = [0u8; 8192];
    loop {
        match reader.read(&mut buf) {
            Ok(0) => return Ok(out),
            Ok(n) => out.extend_from_slice(&buf[..n]),
            Err(_) => return Err(false),
        }
        if out.len() > max { return Err(true); }
    }
}

/// Stock Arti's decoder (`get_decoder` of 2.9.0) for x-zstd.
pub fn stock(encoding: &str, z: &[u8], max: usize) -> Result<Vec<u8>, bool> {
    assert_eq!(encoding, "x-zstd");
    let mut d = async_compression::futures::bufread::ZstdDecoder::new(futures::io::Cursor::new(z));
    d.multiple_members(true);
    all(Blocking(d), max)
}
/// An async reader that never waits, read as an ordinary one.
struct Blocking<R>(R);
impl<R: futures::io::AsyncRead + Unpin> Read for Blocking<R> {
    fn read(&mut self, b: &mut [u8]) -> io::Result<usize> { futures::executor::block_on(futures::io::AsyncReadExt::read(&mut self.0, b)) }
}
