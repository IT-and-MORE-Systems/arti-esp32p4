//! #086 G2: heap of the xz (liblzma) and zstd decoders that Arti's directory
//! client uses, measured through a counting allocator handed to each C library.
//! Usage: g2-decoders FILE xz|zstd|deflate
use std::alloc::{Layout, alloc, dealloc};
use std::ffi::c_void;
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};

static CUR: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);
static LARGEST: AtomicUsize = AtomicUsize::new(0);
static CALLS: AtomicUsize = AtomicUsize::new(0);
const HDR: usize = 16;

unsafe fn c_alloc(size: usize) -> *mut c_void {
    let Ok(l) = Layout::from_size_align(size + HDR, 16) else { return std::ptr::null_mut() };
    let p = unsafe { alloc(l) };
    if p.is_null() { return std::ptr::null_mut(); }
    unsafe { (p as *mut usize).write(size) };
    let now = CUR.fetch_add(size, Relaxed) + size;
    PEAK.fetch_max(now, Relaxed);
    LARGEST.fetch_max(size, Relaxed);
    CALLS.fetch_add(1, Relaxed);
    unsafe { p.add(HDR) as *mut c_void }
}
unsafe fn c_free(ptr: *mut c_void) {
    if ptr.is_null() { return; }
    let p = unsafe { (ptr as *mut u8).sub(HDR) };
    let size = unsafe { (p as *mut usize).read() };
    CUR.fetch_sub(size, Relaxed);
    unsafe { dealloc(p, Layout::from_size_align_unchecked(size + HDR, 16)) };
}

unsafe extern "C" fn lz_alloc(_o: *mut c_void, n: usize, s: usize) -> *mut c_void { unsafe { c_alloc(n * s) } }
unsafe extern "C" fn lz_free(_o: *mut c_void, p: *mut c_void) { unsafe { c_free(p) } }
unsafe extern "C" fn zs_alloc(_o: *mut c_void, s: usize) -> *mut c_void { unsafe { c_alloc(s) } }
unsafe extern "C" fn zs_free(_o: *mut c_void, p: *mut c_void) { unsafe { c_free(p) } }

fn xz(input: &[u8]) -> (u64, serde_like::Extra) {
    use liblzma_sys::*;
    let a = lzma_allocator { alloc: Some(lz_alloc), free: Some(lz_free), opaque: std::ptr::null_mut() };
    let mut s: lzma_stream = unsafe { std::mem::zeroed() };
    s.allocator = &a;
    // As in the directory client: any .xz stream, no memory limit.
    assert_eq!(unsafe { lzma_auto_decoder(&mut s, u64::MAX, 0) }, LZMA_OK);
    let mut out = vec![0u8; 64 * 1024];
    let mut total = 0u64;
    s.next_in = input.as_ptr();
    s.avail_in = input.len();
    let mut usage = 0u64;
    loop {
        s.next_out = out.as_mut_ptr();
        s.avail_out = out.len();
        let rc = unsafe { lzma_code(&mut s, LZMA_FINISH) };
        total += (out.len() - s.avail_out) as u64;
        usage = usage.max(unsafe { lzma_memusage(&s) });
        if rc == LZMA_STREAM_END { break; }
        assert_eq!(rc, LZMA_OK, "xz decode");
    }
    unsafe { lzma_end(&mut s) };
    (total, serde_like::Extra { lib_report: usage, window: 0 })
}

fn zstd(input: &[u8]) -> (u64, serde_like::Extra) {
    use zstd_sys::*;
    let mem = ZSTD_customMem { customAlloc: Some(zs_alloc), customFree: Some(zs_free), opaque: std::ptr::null_mut() };
    let mut fh: ZSTD_FrameHeader = unsafe { std::mem::zeroed() };
    let hr = unsafe { ZSTD_getFrameHeader(&mut fh, input.as_ptr() as *const c_void, input.len()) };
    assert_eq!(hr, 0, "zstd frame header");
    let ds = unsafe { ZSTD_createDStream_advanced(mem) };
    assert!(!ds.is_null());
    unsafe { ZSTD_initDStream(ds) };
    let mut out = vec![0u8; 64 * 1024];
    let mut inb = ZSTD_inBuffer { src: input.as_ptr() as *const c_void, size: input.len(), pos: 0 };
    let mut total = 0u64;
    let mut report = 0usize;
    loop {
        let mut ob = ZSTD_outBuffer { dst: out.as_mut_ptr() as *mut c_void, size: out.len(), pos: 0 };
        let rc = unsafe { ZSTD_decompressStream(ds, &mut ob, &mut inb) };
        assert_eq!(unsafe { ZSTD_isError(rc) }, 0, "zstd decode");
        total += ob.pos as u64;
        report = report.max(unsafe { ZSTD_sizeof_DStream(ds) });
        if rc == 0 && inb.pos == inb.size && ob.pos < ob.size { break; }
    }
    unsafe { ZSTD_freeDStream(ds) };
    (total, serde_like::Extra { lib_report: report as u64, window: fh.windowSize })
}

/// Proposal check: one-shot decode into the caller's output buffer (no window buffer).
fn zstd_oneshot(input: &[u8]) -> (u64, serde_like::Extra) {
    use zstd_sys::*;
    let mem = ZSTD_customMem { customAlloc: Some(zs_alloc), customFree: Some(zs_free), opaque: std::ptr::null_mut() };
    let dctx = unsafe { ZSTD_createDCtx_advanced(mem) };
    assert!(!dctx.is_null());
    // Output bound: the directory client caps document sizes; 8 MiB here (not counted, it is the text).
    let mut out = vec![0u8; 8 << 20];
    let n = unsafe { ZSTD_decompressDCtx(dctx, out.as_mut_ptr() as *mut c_void, out.len(), input.as_ptr() as *const c_void, input.len()) };
    assert_eq!(unsafe { ZSTD_isError(n) }, 0, "zstd one-shot");
    let report = unsafe { ZSTD_sizeof_DCtx(dctx) };
    unsafe { ZSTD_freeDCtx(dctx) };
    (n as u64, serde_like::Extra { lib_report: report as u64, window: 0 })
}

fn deflate(input: &[u8]) -> (u64, serde_like::Extra) {
    // flate2 (miniz_oxide) allocates through Rust; count its state size only.
    use std::io::Read;
    let mut d = flate2::read::ZlibDecoder::new(input);
    let mut out = vec![0u8; 64 * 1024];
    let mut total = 0u64;
    loop { let n = d.read(&mut out).expect("deflate"); if n == 0 { break; } total += n as u64; }
    (total, serde_like::Extra { lib_report: std::mem::size_of::<flate2::Decompress>() as u64, window: 32 * 1024 })
}

/// Rust heap counter for the pure-Rust decoder (lzma-rs).
struct RustCount;
static R_CUR: AtomicUsize = AtomicUsize::new(0);
static R_PEAK: AtomicUsize = AtomicUsize::new(0);
unsafe impl std::alloc::GlobalAlloc for RustCount {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        let p = unsafe { std::alloc::System.alloc(l) };
        if !p.is_null() { let n = R_CUR.fetch_add(l.size(), Relaxed) + l.size(); R_PEAK.fetch_max(n, Relaxed); }
        p
    }
    unsafe fn dealloc(&self, p: *mut u8, l: Layout) { unsafe { std::alloc::System.dealloc(p, l) }; R_CUR.fetch_sub(l.size(), Relaxed); }
    unsafe fn realloc(&self, p: *mut u8, l: Layout, new: usize) -> *mut u8 {
        let q = unsafe { std::alloc::System.realloc(p, l, new) };
        if !q.is_null() { R_CUR.fetch_sub(l.size(), Relaxed); let n = R_CUR.fetch_add(new, Relaxed) + new; R_PEAK.fetch_max(n, Relaxed); }
        q
    }
}
#[global_allocator]
static GA: RustCount = RustCount;

/// lzma-rs: the dictionary grows with the output (up to the declared 8 MiB).
/// Decodes into a sink; reports the decoder's own peak (output not kept).
fn lzma_rs(input: &[u8]) -> (u64, serde_like::Extra) {
    struct Count(u64);
    impl std::io::Write for Count {
        fn write(&mut self, b: &[u8]) -> std::io::Result<usize> { self.0 += b.len() as u64; Ok(b.len()) }
        fn flush(&mut self) -> std::io::Result<()> { Ok(()) }
    }
    let base = R_CUR.load(Relaxed);
    R_PEAK.store(base, Relaxed);
    let mut out = Count(0);
    lzma_rs::lzma_decompress(&mut std::io::BufReader::new(input), &mut out).expect("lzma-rs");
    let peak = R_PEAK.load(Relaxed) - base;
    PEAK.store(peak, Relaxed);
    (out.0, serde_like::Extra { lib_report: peak as u64, window: 0 })
}

mod serde_like { pub struct Extra { pub lib_report: u64, pub window: u64 } }

fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let input = std::fs::read(&a[0]).expect("read input");
    let (out, x) = match a[1].as_str() { "xz" => xz(&input), "zstd" => zstd(&input), "zstd1" => zstd_oneshot(&input), "lzmars" => lzma_rs(&input), "deflate" => deflate(&input), m => panic!("{m}") };
    println!("{{\"file\":{:?},\"method\":{:?},\"in\":{},\"out\":{},\"c_heap_peak\":{},\"c_largest_block\":{},\"c_allocs\":{},\"lib_report\":{},\"window\":{}}}",
             a[0].rsplit('/').next().unwrap_or(""), a[1], input.len(), out, PEAK.load(Relaxed), LARGEST.load(Relaxed),
             CALLS.load(Relaxed), x.lib_report, x.window);
}
