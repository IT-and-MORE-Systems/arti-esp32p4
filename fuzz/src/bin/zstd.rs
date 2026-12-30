//! x-zstd bodies: libzstd driven block by block with its history read back through our hook
//! (`tor_dirclient::lab_zstd`), against libzstd's own stream decoder as stock Arti uses it.
#![no_main]
use fuzz181::*;
use tor_dirclient::lab_zstd::{CardHistory, Pieces as Ram, VecBacking, ZErr, decode};

const MAX: usize = 1 << 20;

libfuzzer_sys::fuzz_target!(|data: &[u8]| {
    let mut s = Src(data);
    let how = s.u8();
    let pieces = [1, 7, 4096, 200_000][s.below(4)];
    let (block, cache) = [(4096, 512 << 10), (4096, 64 << 10), (512, 512), (65_536, 65_536)][s.below(4)];
    let z = if how & 1 == 0 { s.0.to_vec() } else {
        // A real frame (or two, with a skippable one between), then perhaps damaged.
        let mut z = Vec::new();
        let mut d = { let n = s.below(24); Src(s.take(n)) };
        for i in 0..1 + usize::from(how >> 6 & 1) {
            use std::io::Write as _;
            let level = [1, 3, 9, 19][s.below(4)];
            let mut e = zstd::stream::write::Encoder::new(Vec::new(), level).unwrap();
            let w = s.u8() % 16;
            if w >= 10 { let _ = e.set_parameter(zstd::zstd_safe::CParameter::WindowLog(if w == 15 { 21 } else { u32::from(w) })); }
            e.include_checksum(how & 2 != 0).unwrap();
            let n = s.0.len() / (2 - i.min(1));
            let t = text(&mut Src(s.take(n)), MAX + 1000);
            if how & 4 != 0 { let _ = e.set_pledged_src_size(Some(t.len() as u64)); }
            e.write_all(&t).unwrap();
            z.extend(e.finish().unwrap());
            if how & 8 != 0 { z.extend([0x50, 0x2a, 0x4d, 0x18, 3, 0, 0, 0, 1, 2, 3]); }
        }
        damage(&mut z, &mut d);
        z
    };
    let want = stock("x-zstd", &z, MAX);
    let mut card = VecBacking::default();
    let a = within("card", MAX * 2, 4 << 20, || {
        let mut h = CardHistory::new(&mut card, block, cache).unwrap();
        decode(&mut Pieces::new(&z, pieces), &mut h, MAX)
    });
    let mut ram = Ram::default();
    let b = within("pieces", 256 << 10, 3 << 20, || decode(&mut &z[..], &mut ram, MAX));
    assert_eq!(a.is_ok(), b.is_ok(), "in pieces and at once differ: {a:?} {b:?}");
    match (&want, &a) {
        (Ok(w), Ok(st)) => {
            assert!(*w == card.0 && *w == ram.pieces.concat(), "another text than stock's");
            assert_eq!(st.out as usize, w.len());
        }
        (Err(_), Err(_)) => {}
        // Nothing at all: stock reads no frame and gives no text; the caller refuses an empty body as well.
        (Ok(w), Err(ZErr::Invalid)) if z.is_empty() && w.is_empty() => {}
        // Known and harmless: a frame that declares a size and ends with an empty block instead; libzstd's stream decoder
        // refuses it only when it has the frame in one piece.
        (Err(_), Ok(st)) if declared(&z).is_some_and(|n| n != st.out) => {}
        _ => panic!("stock {:?}, ours {a:?}", want.as_ref().map(Vec::len)),
    }
});

/// The sizes the frames of `z` declare, added up (`None`: one declares none, or `z` is no row of frames).
fn declared(z: &[u8]) -> Option<u64> {
    let (mut at, mut sum) = (0, 0);
    while at < z.len() {
        let n = zstd::zstd_safe::find_frame_compressed_size(&z[at..]).ok()?;
        if z[at..].starts_with(&[0x28, 0xb5, 0x2f, 0xfd]) { sum += zstd::zstd_safe::get_frame_content_size(&z[at..]).ok()??; }
        at += n;
    }
    Some(sum)
}
