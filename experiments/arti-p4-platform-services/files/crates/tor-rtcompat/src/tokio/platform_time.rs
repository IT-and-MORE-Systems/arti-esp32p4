use std::io;
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

/// Internal offline platform clock. Device boot never consults ambient calendar time.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Source { None, Manual, Rtc, Network, TorVerified }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Validity { Unset, Plausible, Trusted }

#[derive(Clone, Copy, Debug)]
pub struct Snapshot {
    pub utc: Option<SystemTime>,
    pub source: Source,
    pub validity: Validity,
    pub generation: u64,
}

struct Anchor {
    monotonic: Instant,
    snapshot: Snapshot,
}

pub struct PlatformTime {
    inner: Mutex<Anchor>,
    development_manual: bool,
}

// Bound both SystemTime and integer conversion on Windows and time64 ESP-IDF.
const MAX_MS: u64 = 253_402_300_799_999; // last millisecond of year 9999
fn unavailable() -> io::Error { io::Error::other("platform UTC unavailable or generation changed") }

impl PlatformTime {
    pub fn cold(development_manual: bool) -> Self {
        Self {
            inner: Mutex::new(Anchor {
                monotonic: Instant::now(),
                snapshot: Snapshot { utc: None, source: Source::None, validity: Validity::Unset, generation: 0 },
            }),
            development_manual,
        }
    }

    fn current(anchor: &Anchor) -> Snapshot {
        let mut s = anchor.snapshot;
        if let Some(base) = s.utc {
            let maximum = UNIX_EPOCH + Duration::from_millis(MAX_MS);
            match base.checked_add(anchor.monotonic.elapsed()) {
                Some(t) if t <= maximum => s.utc = Some(t),
                _ => { s.utc = Some(maximum); s.validity = Validity::Unset; }
            }
        }
        s
    }

    pub fn snapshot(&self) -> Snapshot {
        Self::current(&self.inner.lock().expect("clock mutex"))
    }

    pub fn update(&self, ms: i64, source: Source, rtc_continuity: bool) -> io::Result<()> {
        let ms = u64::try_from(ms).ok().filter(|v| *v <= MAX_MS).ok_or_else(unavailable)?;
        let utc = UNIX_EPOCH.checked_add(Duration::from_millis(ms)).ok_or_else(unavailable)?;
        let mut anchor = self.inner.lock().expect("clock mutex");
        let generation = anchor.snapshot.generation.checked_add(1).ok_or_else(unavailable)?;
        let validity = match source {
            Source::None => return Err(unavailable()),
            Source::Manual if self.development_manual => Validity::Trusted,
            // A trusted owner must attest continuity since the previous trusted set.
            Source::Rtc if rtc_continuity && Self::current(&anchor).validity == Validity::Trusted => Validity::Trusted,
            _ if ms >= 1_796_601_600_000 => Validity::Plausible, // 2026-12-07 laboratory build floor
            _ => Validity::Unset,
        };
        *anchor = Anchor { monotonic: Instant::now(), snapshot: Snapshot { utc: Some(utc), source, validity, generation } };
        Ok(())
    }

    /// Keep the anchored estimate for existing infallible trait readers.
    pub fn revoke(&self) -> io::Result<()> {
        let mut a = self.inner.lock().expect("clock mutex");
        a.snapshot.generation = a.snapshot.generation.checked_add(1).ok_or_else(unavailable)?;
        a.snapshot.validity = Validity::Unset;
        Ok(())
    }

    pub(super) fn admit(&self) -> io::Result<u64> {
        let s = self.snapshot();
        if s.validity == Validity::Trusted { Ok(s.generation) } else { Err(unavailable()) }
    }

    pub(super) fn validate(&self, generation: u64) -> io::Result<()> {
        if self.admit()? == generation { Ok(()) } else { Err(unavailable()) }
    }
}
