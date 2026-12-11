//! #097 (LAB ONLY): the ESP32-P4's SHA engine and big number accelerator for
//! the Tor side, behind tor-llcrypto's own functions (`lab_hw`).
//!
//! At boot (`boot`), before any directory work: the backend is installed but
//! off; a short set of known-answer vectors runs through it (SHA inputs up to
//! 4 KiB, a valid and a forged signature per RSA key size); only if every one
//! matches, it is turned on: SHA from 256 bytes, RSA always. Those two
//! choices come from the board's timing of #097 (`torhw`: the engine is
//! slower than software below 256 bytes and faster above; RSA is faster at
//! 1024, 2048 and 3072 bits). Console `torhw` runs every vector (also the 1 MB
//! inputs and all 30 RSA cases) and the timing again. Rows carry counts and
//! times only.
use arti_client::lab_observe::hw as lab_hw;
use serde_json::{Value, json};
use std::time::Instant;

unsafe extern "C" {
    fn sgtor_hw_sha(alg: u32, parts: *const *const u8, lens: *const usize, n: usize, out: *mut u8, out_len: usize) -> i32;
    fn sgtor_hw_rsa_verify_raw(key: *const u8, key_len: usize, hashed: *const u8, hashed_len: usize,
                               sig: *const u8, sig_len: usize) -> i32;
}

fn sha(alg: u32, parts: &[&[u8]], out: &mut [u8]) -> bool {
    let ptrs: Vec<*const u8> = parts.iter().map(|p| p.as_ptr()).collect();
    let lens: Vec<usize> = parts.iter().map(|p| p.len()).collect();
    // SAFETY: pointers and lengths describe the caller's slices; `out` is writable.
    unsafe { sgtor_hw_sha(alg, ptrs.as_ptr(), lens.as_ptr(), parts.len(), out.as_mut_ptr(), out.len()) == 0 }
}

fn rsa(key: &[u8], hashed: &[u8], sig: &[u8]) -> Option<bool> {
    // SAFETY: the slices are valid for the call.
    match unsafe { sgtor_hw_rsa_verify_raw(key.as_ptr(), key.len(), hashed.as_ptr(), hashed.len(), sig.as_ptr(), sig.len()) } {
        1 => Some(true),
        0 => Some(false),
        _ => None,
    }
}

/// The backend alone (no software fallback): what the vectors check.
fn hw_only_sha(alg: u32, parts: &[&[u8]]) -> Vec<u8> {
    let mut out = vec![0u8; if alg == 1 { 20 } else { 32 }];
    if sha(alg, parts, &mut out) { out } else { Vec::new() }
}

/// SHA-256 from this length on the engine (see the module docs).
const SHA_MIN: usize = 256;

fn kat(max_len: usize, all_rsa: bool) -> (u32, u32, u32, Vec<String>) {
    let skipped = std::cell::Cell::new(0u32);
    let sha_t = |alg: u32, parts: &[&[u8]]| -> Vec<u8> { hw_only_sha(alg, parts) };
    // At boot: the valid signature and the flipped signature bit of each key
    // (32-byte digests); the others answer as the vector expects (skipped).
    let quick = |key: &[u8], h: &[u8], s: &[u8]| -> bool {
        lab_hw::kat::RSA.iter().any(|v| v.decoded().is_some_and(|(k2, h2, s2)| k2 == key && h2 == h && s2 == s)
            && h.len() == 32 && (v.what.starts_with("valid") || v.what.starts_with("bit flipped in the signature")))
    };
    let rsa_t = |key: &[u8], h: &[u8], s: &[u8]| -> bool {
        if !all_rsa && !quick(key, h, s) {
            skipped.set(skipped.get() + 1);
            return lab_hw::kat::RSA.iter().find(|v| v.decoded().is_some_and(|(k2, h2, s2)| k2 == key && h2 == h && s2 == s))
                .is_some_and(|v| v.valid);
        }
        rsa(key, h, s).unwrap_or(!lab_hw::kat::soft_rsa(key, h, s))
    };
    let (pass, fail, names) = lab_hw::kat::run_upto(max_len, &sha_t, &lab_hw::kat::soft_sha, &rsa_t);
    (pass, fail, skipped.get(), names)
}

/// Microseconds per call of `f`, best of three rounds of `n` calls.
fn time_us(n: u32, f: &dyn Fn()) -> f64 {
    let mut best = f64::MAX;
    for _ in 0..3 {
        let t = Instant::now();
        for _ in 0..n { f() }
        best = best.min(t.elapsed().as_secs_f64() * 1e6 / f64::from(n));
    }
    best
}

/// SHA-256 at a few lengths and one RSA check per key size: software and engine.
fn bench() -> (Value, usize, bool) {
    let mut rows = Vec::new();
    let mut min = usize::MAX;
    for len in [64usize, 256, 512, 1024, 4096, 65536] {
        let data: Vec<u8> = (0..len).map(|i| i as u8).collect();
        let n = if len >= 65536 { 4 } else { 40 };
        let soft = time_us(n, &|| { std::hint::black_box(lab_hw::kat::soft_sha(256, &[&data])); });
        let hard = time_us(n, &|| { std::hint::black_box(hw_only_sha(256, &[&data])); });
        if hard < soft && min == usize::MAX { min = len; }
        if hard >= soft { min = usize::MAX; }
        rows.push(json!(["sha256", len, (soft * 10.0).round() / 10.0, (hard * 10.0).round() / 10.0]));
    }
    let mut rsa_faster = true;
    for v in lab_hw::kat::RSA.iter().filter(|v| v.valid && v.what.starts_with("valid (32")) {
        let Some((k, h, s)) = v.decoded() else { continue };
        let soft = time_us(2, &|| { std::hint::black_box(lab_hw::kat::soft_rsa(&k, &h, &s)); });
        let hard = time_us(2, &|| { std::hint::black_box(rsa(&k, &h, &s)); });
        rsa_faster &= hard < soft;
        rows.push(json!(["rsa", v.bits, (soft * 10.0).round() / 10.0, (hard * 10.0).round() / 10.0]));
    }
    (Value::Array(rows), min, rsa_faster)
}

/// At boot: install, check, turn on. Returns the row.
pub fn boot() -> Value {
    lab_hw::install(lab_hw::Backend { sha, rsa_verify_raw: rsa });
    lab_hw::set(false, false, usize::MAX);
    let t = Instant::now();
    let (pass, fail, skipped, names) = kat(4096, false);
    let kat_ms = t.elapsed().as_millis() as u64;
    if fail > 0 {
        return json!({"event":"hw","tag":"boot","kat_pass":pass,"kat_fail":fail,"kat_failed":names,"on":false});
    }
    lab_hw::set(true, true, SHA_MIN);
    json!({"event":"hw","tag":"boot","kat_pass":pass,"kat_fail":0,"kat_skipped":skipped,"kat_ms":kat_ms,
           "sha_on":true,"sha_min":SHA_MIN,"rsa_on":true})
}

/// Console "torhw": every vector, the timing, the state (nothing is changed).
pub fn report() -> Value {
    let t = Instant::now();
    let (pass, fail, skipped, names) = kat(usize::MAX, true);
    let kat_ms = t.elapsed().as_millis() as u64;
    let (rows, _, _) = bench();
    let (sha_on, rsa_on, min) = lab_hw::state();
    json!({"event":"hw","tag":"asked","kat_pass":pass,"kat_fail":fail,"kat_failed":names,"kat_skipped":skipped,
           "kat_ms":kat_ms,"bench_us":rows,"sha_on":sha_on,"sha_min":if sha_on { min } else { 0 },"rsa_on":rsa_on})
}
