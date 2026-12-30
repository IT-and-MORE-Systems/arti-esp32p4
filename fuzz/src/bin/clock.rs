//! The clock's estimate from what relays say in NETINFO: any skew, any order, against the rule written down again.
#![no_main]
#[allow(dead_code)]
#[path = "../../../p4-tor/src/clock.rs"]
mod clock;
use fuzz181::*;
use clock::{Kind, TrustedClock};
use std::time::{Duration, Instant};
use tor_proto::ClockSkew;

libfuzzer_sys::fuzz_target!(|data: &[u8]| {
    let mut s = Src(data);
    let t0 = Instant::now();
    // Any skew NETINFO can give, or a small one: its time has 32 bits, and our own clock ends with the year 9999, so
    // 2^48 ms (8,900 years) is more than any. (Beyond some 10^18 ms the median's difference would leave 64 bits.)
    let mut skew = |s: &mut Src<'_>| {
        let ms = match s.u8() % 4 { 0 => s.u64() >> (s.u8() % 48 + 16), 1 => s.u64() % 90_000, 2 => u64::from(u32::MAX) * 1000, _ => 0 };
        let d = Duration::from_millis(ms);
        match s.u8() % 3 { 0 => ClockSkew::Slow(d), 1 => ClockSkew::Fast(d), _ => ClockSkew::None }
    };
    let floor = if s.u8() & 1 == 0 { 0 } else { s.u64() >> 31 };
    let now_ms = if s.u8() & 1 == 0 { 1_893_456_000_000 } else { (s.u64() >> 22) as i64 };
    let mut c = TrustedClock::new(t0, floor, None, Some(now_ms));
    let mut at = t0;
    let mut told: std::collections::BTreeMap<Vec<u8>, i64> = Default::default();
    while !s.done() {
        at += Duration::from_millis(s.below(1 << 22) as u64);
        match s.u8() % 6 {
            0..=2 => {
                let (id, k) = (vec![s.u8() % 9], skew(&mut s));
                let v = clock::relay_origin_ms(k, now_ms);
                if c.note(id.clone(), if v & 1 == 0 { Kind::Guard } else { Kind::Fallback }, k, now_ms, Duration::ZERO, 0, at) { told.insert(id, v); }
            }
            3 => {
                let r = c.accept(at);
                // The rule: three or more, the median, a strict majority and at least three within 30 s of it.
                let mut v: Vec<i128> = told.values().map(|x| i128::from(*x)).collect();
                v.sort_unstable();
                let n = v.len();
                let ok = n >= 3 && {
                    let m = if n % 2 == 1 { v[n / 2] } else { v[n / 2 - 1] + (v[n / 2] - v[n / 2 - 1]) / 2 };
                    let agree = v.iter().filter(|x| (**x - m).abs() <= 30_000).count();
                    agree >= 3 && 2 * agree > n
                };
                if r.is_ok() { assert!(ok, "an estimate against the rule"); assert!(c.now_ms(at) >= c.floor_ms()); }
            }
            4 => {
                let before = c.now_ms(at);
                let obs: Vec<(Vec<u8>, i64)> = (0..s.below(6)).map(|i| (vec![i as u8], clock::relay_origin_ms(skew(&mut s), now_ms))).collect();
                let r = c.reestimate(&obs, at);
                assert!((c.now_ms(at) - before).abs() <= 1, "a new estimate moved the clock at once ({r:?})");
            }
            _ => { let va = (now_ms / 1000) as u64; let r = c.check_consensus(va.wrapping_add(s.u64() >> 40), va + 10_000, at); if r.is_ok() { assert!(c.ready().is_ok()) } }
        }
        let _ = (c.status(at), c.slew_left_ms(at));
    }
});
