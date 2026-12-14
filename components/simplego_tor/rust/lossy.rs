//! #112: console output that never panics. A write to stdout or stderr that
//! fails (the Phone's USB console returns EIO when no USB host is seen) is
//! dropped and counted; `println!`/`eprintln!` would panic instead.
//!
//! The archive's builds also send every libc `write` of the archive through
//! `sgtor_stdio_write` (objcopy), which reports a failed write to fd 1 or 2 as
//! done: std's own `print!`, `eprint!` and panic messages, in any crate, can
//! then not fail either. This module is the Rust side's own writer.
use std::io::{self, Write};
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};

static DROPPED: AtomicUsize = AtomicUsize::new(0);

/// Which console stream.
#[derive(Clone, Copy)]
enum Fd { Out, Err }

/// A writer to stdout or stderr whose writes never fail.
pub struct Lossy(Fd);

impl Lossy {
    pub fn stdout() -> Self { Lossy(Fd::Out) }
    pub fn stderr() -> Self { Lossy(Fd::Err) }
}

impl Write for Lossy {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        let r = match self.0 {
            Fd::Out => io::stdout().lock().write_all(b),
            Fd::Err => io::stderr().lock().write_all(b),
        };
        if r.is_err() { DROPPED.fetch_add(b.len(), Relaxed); }
        Ok(b.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        let _ = match self.0 { Fd::Out => io::stdout().flush(), Fd::Err => io::stderr().flush() };
        Ok(())
    }
}

/// One line on stdout, dropped if the console fails.
pub fn line(s: std::fmt::Arguments<'_>) {
    let mut w = Lossy::stdout();
    let _ = w.write_fmt(s);
    let _ = w.write_all(b"\n");
}

/// Bytes this writer dropped so far.
pub fn dropped() -> usize { DROPPED.load(Relaxed) }

#[cfg(feature = "board")]
unsafe extern "C" {
    /// The C side's count of console bytes dropped by `sgtor_stdio_write`.
    fn sgtor_stdio_dropped() -> usize;
}

/// Bytes dropped by the libc-level guard (board only).
pub fn dropped_libc() -> usize {
    #[cfg(feature = "board")]
    { unsafe { sgtor_stdio_dropped() } }
    #[cfg(not(feature = "board"))]
    { 0 }
}

/// #112 LAB: write to stderr and stdout through every path Rust code uses
/// (std's `eprintln!`/`println!`, a `tracing` event, this writer) and say
/// whether it came back. With fd 2 failing (the desk's `torstderr`), a panic
/// here would be the Phone's "failed printing to stderr".
#[cfg(feature = "lab")]
#[unsafe(no_mangle)]
pub extern "C" fn sgtor_lab_stderr_probe() -> u32 {
    let before = (dropped(), dropped_libc());
    eprintln!("sgtor stderr probe (eprintln)");
    eprint!("sgtor stderr probe (eprint)\n");
    let _ = writeln!(io::stderr(), "sgtor stderr probe (writeln, result ignored)");
    let _ = writeln!(Lossy::stderr(), "sgtor stderr probe (lossy)");
    tracing::warn!("sgtor stderr probe (tracing)");
    println!("SG112 {{\"event\":\"stderr_probe\",\"returned\":true,\"dropped_rust\":{},\"dropped_libc\":{}}}",
             dropped() - before.0, dropped_libc() - before.1);
    1
}
