# Draft upstream report (not submitted)

Status: draft for Sascha to review. Nothing here has been sent to the Arti project.
Checked on 2026-12-08: no open or closed issue, merge request or commit in the public
tracker covers this, and the code is unchanged in the current release.
Checked again on 2026-12-09: `main` at `fedf5422` (merged 2026-12-09) still splits the text at
`unsigned_body_len` in `set_unverified_consensus_text`, `state.rs` there is byte for byte the
file this patch was made against, the patch applies with `git apply --check`, and the
changelog up to Arti 2.9.0 (1 December 2026) has no entry about consensus diffs or the
signed-part digest. The issue tracker refused automated access that day (HTTP 403), so the
tracker part of the check is from 2026-12-08 only.

## Title

tor-dirmgr: consensus diffs are never requested because the signed-part digest stops before `directory-signature `

## Summary

`GetConsensusState::set_unverified_consensus_text` (parse2 path, tor-dirmgr 0.49.0, Arti 2.9.0
has the same code) computes `ConsensusMeta::sha3_256_of_signed` over the text up to
`parsed.sigs.unsigned_body_len`. That offset is the start of the first `directory-signature`
item, so the hash ends with the newline before it. dir-spec defines the signed part as
running through the `directory-signature ` token including the trailing space, and
`tor-consdiff` uses `CONSENSUS_SIGNED_SHA3_256_HASH_TAIL = "directory-signature "` for the
same purpose.

Effect: the `X-Or-Diff-From-Consensus` value that Arti sends never matches the digest a
cache computed for the same document. Caches therefore cannot serve a diff and always
return the full consensus (about 3.6 MB for the microdescriptor flavour), on every update.
Arti never reports an error; it just downloads the whole document each time.

## How it was seen

A device that keeps its previous consensus asked for an update and received a full
document each time. After hashing through `directory-signature ` the same device was
offered a diff by a live Tor cache. On the host twin the diff (40,392 B against a full
3,575,849 B consensus) was applied and passed Arti's unchanged checks ("Applying a consensus
diff", "Marked consensus usable."). On an ESP32-P4 board three hourly updates on live Tor were
diffs of 23,455 to 24,647 B, and one after a 13 h old base was 183,959 B; all were applied.

## Fix

Hash through the token including the space, and keep the whole-document digest unchanged.
Patch: `0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` (adds
`ConsensusMeta::from_parsed_text`, uses it in `set_unverified_consensus_text`, two tests).

## Test

`signed_part_includes_signature_token` in `docmeta.rs` uses fixed vectors computed outside
Arti with Python `hashlib.sha3_256` over `testdata/mdconsensus2.txt`: signed part
`1314a6b3...94317`, whole document `b20a351c...d4910`. The old boundary gives
`997b5461...`. A second test in `state.rs` runs the real parse path on
`testdata/mdconsensus1.txt` (signed `25ecd2ae...`, old `014ede92...`). Both fail on the old
code and pass on the fixed code (`cargo test -p tor-dirmgr --lib --features static -- signed`;
on the old code the second test reports `014ede92...` against the expected `25ecd2ae...`).

## Open question for maintainers

Is the digest of the signed part stored anywhere that survives upgrades (sqlite
`consensus_meta`)? Stored values from the old code would no longer match the new ones,
so the first update after an upgrade would be a full download again, as today. That seems
acceptable but is worth a line in the changelog.
