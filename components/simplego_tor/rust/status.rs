//! #096: the raw state behind `simplego_tor_status.h` (LAB ONLY).
//!
//! The session (`board_smp.rs`) records where it is and what Arti's bootstrap
//! status says; `sgtor_status_raw` (`board_smp.rs`) adds the live counters and
//! hands one copy to the C side, which derives the phase, rounds, and splits
//! it into the PUBLIC and UNLOCKED structs. Nothing here holds an identity,
//! an address, a name, a key or a time of activity: stages, counts and ages.
use std::sync::Mutex;

/// Where the Tor session is (`Raw::svc`).
pub const SVC_OFF: u8 = 0;
/// Reading the Guard state and the stored directory from flash.
pub const SVC_LOADING: u8 = 1;
/// Establishing the clock from authenticated relays.
pub const SVC_CLOCK: u8 = 2;
/// Arti bootstraps (`Raw::stage`).
pub const SVC_ARTI: u8 = 3;
/// The transport is installed: streams can open.
pub const SVC_READY: u8 = 4;
/// The session ended with an error.
pub const SVC_FAILED: u8 = 5;
/// #098: the clock is set; the stored directory's load (started at boot) is
/// being waited for.
pub const SVC_DIR_WAIT: u8 = 6;

/// Arti's directory stage, from its bootstrap status (`Raw::stage`, `Raw::next_stage`).
pub const STAGE_NONE: u8 = 0;
pub const STAGE_CONSENSUS: u8 = 1;
pub const STAGE_CERTS: u8 = 2;
pub const STAGE_MICRODESCS: u8 = 3;
pub const STAGE_USABLE: u8 = 4;

/// Blocked reasons, as `sg_tor_blocked_t`.
pub const BLOCKED_NONE: u8 = 0;
pub const BLOCKED_CLOCK: u8 = 1;
pub const BLOCKED_DIR_EXPIRED: u8 = 2;
pub const BLOCKED_GUARD_UNREACHABLE: u8 = 3;
pub const BLOCKED_NO_NETWORK: u8 = 4;
pub const BLOCKED_FAILED: u8 = 5;
/// #103: the start exceeded its memory ceiling.
pub const BLOCKED_MEMORY: u8 = 6;

/// #105: an 8-bit count or mode not known yet.
pub const UNKNOWN_U8: u8 = 0xFF;
pub const UNKNOWN_U16: u16 = u16::MAX;
pub const UNKNOWN_U32: u32 = u32::MAX;
pub const UNKNOWN_AGE: i64 = i64::MIN;

/// One copy for the C side (`sgtor_raw_t` in sg_tor_status.c; same layout,
/// both sides check the size).
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Raw {
    pub svc: u8,
    /// Directory stage of the current directory.
    pub stage: u8,
    /// Arti's channels work ("connecting successfully").
    pub conn_ok: u8,
    /// Arti's bootstrap status, `as_frac` in percent (0 before Arti starts).
    pub pct: u8,
    /// A newer directory being fetched while one is in use.
    pub next_stage: u8,
    pub next_pct: u8,
    /// A stored directory was loaded from flash at the start.
    pub dir_stored: u8,
    /// `sg_tor_exit_t`.
    pub exit: u8,
    pub arti_blocked: u8,
    pub clock_blocked: u8,
    /// Arti's `ready_for_traffic`.
    pub arti_ready: u8,
    /// #105: Arti's vanguard mode in use: 0 off, 1 lite, 2 full (UNKNOWN_U8 before the client exists).
    pub vanguards: u8,
    /// Authenticated relays that told the time, and of them those within 30 s
    /// of the median (UNKNOWN_U16 before an estimate).
    pub clock_heard: u16,
    pub clock_agree: u16,
    /// Done and total of the current directory stage (certificates, microdescriptors).
    pub stage_done: u32,
    pub stage_total: u32,
    /// Spread of the agreeing relays (-1 before an estimate).
    pub clock_spread_ms: i32,
    /// Relays in the usable directory (0: none yet).
    pub dir_relays: u32,
    /// Primary Guards Arti would use now (UNKNOWN_U32 before the client exists).
    pub guards_usable: u32,
    pub circ_open: u32,
    /// Multi-hop circuits built in this session.
    pub circ_built: u32,
    pub onion_streams: u32,
    /// #105: primary Guards Arti keeps (its guard parameters; UNKNOWN_U32 before the client exists).
    pub guards_primary: u32,
    /// #133: Tor's channel kilobytes received since boot (wrapping; the estimate's consensus progress).
    pub pad2: u32,
    /// Consensus age (trusted now minus valid-after), seconds; UNKNOWN_AGE before the clock.
    pub dir_age_s: i64,
    /// Tor's heap now, bytes.
    pub heap: u64,
}

pub const RAW_SIZE: usize = 72;
const _: () = assert!(std::mem::size_of::<Raw>() == RAW_SIZE);

impl Raw {
    pub const ZERO: Raw = Raw {
        svc: SVC_OFF, stage: STAGE_NONE, conn_ok: 0, pct: 0, next_stage: STAGE_NONE, next_pct: 0, dir_stored: 0,
        exit: 0, arti_blocked: BLOCKED_NONE, clock_blocked: BLOCKED_NONE, arti_ready: 0, vanguards: UNKNOWN_U8,
        clock_heard: 0, clock_agree: UNKNOWN_U16, stage_done: 0, stage_total: 0, clock_spread_ms: -1,
        dir_relays: 0, guards_usable: UNKNOWN_U32, circ_open: 0, circ_built: 0, onion_streams: 0, guards_primary: UNKNOWN_U32, pad2: 0,
        dir_age_s: UNKNOWN_AGE, heap: 0,
    };
}

static RAW: Mutex<Raw> = Mutex::new(Raw::ZERO);
/// Circuits built before this session (the counter is global).
static BUILT_BASE: Mutex<u32> = Mutex::new(0);

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}

/// The stored part (the session's records).
pub fn get() -> Raw { *lock(&RAW) }

pub fn update(f: impl FnOnce(&mut Raw)) { f(&mut lock(&RAW)) }

/// A new session: everything unknown again; `built` is the circuit counter now.
pub fn begin(built: u32) {
    *lock(&RAW) = Raw { svc: SVC_LOADING, ..Raw::ZERO };
    *lock(&BUILT_BASE) = built;
}

pub fn set_svc(svc: u8) { update(|r| r.svc = svc) }

/// Circuits built in this session, from the global counter.
pub fn built_since(built: u32) -> u32 { built.saturating_sub(*lock(&BUILT_BASE)) }

/// One directory part of Arti's status text ("fetching microdescriptors (12/7000)").
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DirStage { pub stage: u8, pub done: u32, pub total: u32 }

fn counts(s: &str) -> (u32, u32) {
    let Some(open) = s.rfind('(') else { return (0, 0) };
    let inner = s[open + 1..].split(')').next().unwrap_or("");
    let mut it = inner.split('/').map(|x| x.trim().parse::<u32>().unwrap_or(0));
    (it.next().unwrap_or(0), it.next().unwrap_or(0))
}

pub fn dir_stage(part: &str) -> DirStage {
    let (stage, (done, total)) = if part.contains("fetching microdescriptors") {
        (STAGE_MICRODESCS, counts(part))
    } else if part.contains("fetching authority certificates") {
        (STAGE_CERTS, counts(part))
    } else if part.contains("fetching a consensus") {
        (STAGE_CONSENSUS, (0, 0))
    } else if part.contains("is usable") {
        (STAGE_USABLE, (0, 0))
    } else {
        (STAGE_NONE, (0, 0))
    };
    DirStage { stage, done, total }
}

/// Arti's status text ("N%: <conn>; directory is <cur>[; next directory is
/// <next>]"): whether the channels work, the current and the next directory
/// stage. None for a blocked status ("Stuck at N%: ..."), which names neither.
/// Arti says the text is for people; the board's tests (status_text_*) pin
/// the forms this lab Arti writes.
pub fn parse(text: &str) -> Option<(bool, DirStage, Option<DirStage>)> {
    if text.starts_with("Stuck at") { return None; }
    let body = text.split_once(": ").map_or(text, |(_, b)| b);
    let (cur, next) = match body.split_once("; next directory is ") {
        Some((c, n)) => (c, Some(n)),
        None => (body, None),
    };
    let conn_ok = cur.contains("connecting successfully");
    let dir_part = cur.split_once("; ").map_or("", |(_, d)| d);
    Some((conn_ok, dir_stage(dir_part), next.map(dir_stage)))
}

/// Percent of a next directory's fetch: microdescriptors carry the work.
pub fn next_pct(d: &DirStage) -> u8 {
    match d.stage {
        STAGE_MICRODESCS if d.total > 0 => ((u64::from(d.done) * 100) / u64::from(d.total)).min(100) as u8,
        STAGE_USABLE => 100,
        _ => 0,
    }
}

/// Arti's blockage kind as a reason code.
pub fn arti_blocked(kind: Option<&arti_client::status::BlockageKind>) -> u8 {
    use arti_client::status::BlockageKind as K;
    match kind {
        None | Some(K::Disabled) => BLOCKED_NONE,
        Some(K::Offline) => BLOCKED_NO_NETWORK,
        Some(K::ClockSkewed) => BLOCKED_CLOCK,
        Some(K::CantBootstrap) => BLOCKED_DIR_EXPIRED,
        Some(_) => BLOCKED_GUARD_UNREACHABLE,
    }
}

/// The clock rule's reason code (`clock::Reason::code`) as a reason code.
pub fn clock_blocked(code: &str) -> u8 {
    match code {
        "no_consensus" | "consensus_older_than_floor" | "outside_consensus" => BLOCKED_DIR_EXPIRED,
        _ => BLOCKED_CLOCK,
    }
}

/// Record one of Arti's bootstrap events.
pub fn note_bootstrap(st: &arti_client::status::BootstrapStatus) {
    let pct = (st.as_frac() * 100.0).round().clamp(0.0, 100.0) as u8;
    let blocked = st.blocked();
    let code = arti_blocked(blocked.as_ref().map(|b| b.kind()).as_ref());
    let ready = st.ready_for_traffic();
    let parsed = parse(&st.to_string());
    update(|r| {
        r.pct = pct;
        r.arti_blocked = code;
        r.arti_ready = u8::from(ready);
        if let Some((conn_ok, cur, next)) = parsed {
            r.conn_ok = u8::from(conn_ok);
            r.stage = cur.stage;
            r.stage_done = cur.done;
            r.stage_total = cur.total;
            r.next_stage = next.map_or(STAGE_NONE, |n| n.stage);
            r.next_pct = next.as_ref().map_or(0, next_pct);
        }
    });
}
