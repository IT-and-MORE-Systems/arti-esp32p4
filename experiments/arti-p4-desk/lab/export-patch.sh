#!/bin/sh
# #092: write lab092.patch, the Arti lab against its #090 state (commit
# "lab090 state (start of #092)", the working tree of lab090.patch).
# #096: with WHICH 096, write lab096.patch, the lab against its #092 state
# (commit "lab092 state (start of #096)", the working tree of lab092.patch).
# #097: with WHICH 097, write lab097.patch, the lab against its #096 state
# (commit "lab096 state (start of #097)", lab092.patch and lab096.patch applied).
# #098: with WHICH 098, write lab098.patch, the lab against its #097 state
# (commit "lab097 state (start of #098)", lab097.patch applied on top).
# #099: with WHICH 099, write lab099.patch, the lab against its #098 state
# (commit "lab098 state (start of #099)", lab098.patch applied on top).
# #100: with WHICH 100, write lab100.patch, the lab against its #099 state
# (commit "lab099 state (start of #100)", lab099.patch applied on top).
# #101: with WHICH 101, write lab101.patch, the lab against its #100 state
# (commit "lab100 state (start of #101)"): the host twin's relay list only.
# #102: with WHICH 102, write lab102.patch, the lab against its #101 state
# (commit "lab101 state (start of #102)"): the allocator's large-block table.
# #103: with WHICH 103, write lab103.patch, the lab against its #102 state
# (commit "lab102 state (start of #103)"): v4 slots, file slots, ceiling.
# #105: with WHICH 105, write lab105.patch, the lab against its #103 state
# (commit "lab103 state (start of #105)"): the lent block, feature lab.
# #106: with WHICH 106, write lab106.patch, the lab against its #105 state
# (commit "lab105 state (start of #106)"): one consensus load, stop, list hint.
# #107: with WHICH 107, write lab107.patch, the lab against its #106 state
# (commit "lab106 state (start of #107)"): the start's load threads are ended.
# #108: with WHICH 108, write lab108.patch, the lab against its #107 state
# (commit "lab107 state (start of #108)"): the lend path removed.
# #113: with WHICH 113, write lab113.patch, the lab against its #112 state
# (commit "lab112 state (start of #113)"): the arena in the allocator, the
# snapshot vector reserved exactly, the arena host test.
# #114: with WHICH 114, write lab114.patch, the lab against its #113 state
# (commit "lab113 state (start of #114)"): the region's fixed layout in the
# allocator's host twin, blocks leaving the region below the threshold, the
# text place's step growth (tor-llcrypto, tor-dirclient, tor-consdiff), the
# save's need measured, the layout host test; and lzma-rs-lab114.patch beside
# it (the decoder's growth function in the vendored lzma-rs).
# #114 follow-up: with WHICH 114.1, write lab114.1.patch, the lab against its
# #114 state (commit "lab114 state (start of #114 follow-up)"): the save's
# snapshot fallible (one block asked for fallibly, sorted in place), the
# deferral, the lab switch sgtor_lab_save_fail, the host test.
# #109: with WHICH 109, write lab109.patch, the lab against its #108 state
# (commit "lab108 state (start of #109)"): the store's texts deflated in RAM,
# the dictionary limit of the .xz branch, and lzma-rs-lab109.patch beside it
# (the vendored lzma-rs in p4-deps, which the other patches leave out).
# #110: with WHICH 110, write lab110.patch, the lab against its #109 state
# (commit "lab109 state (start of #110)"): the previous directory for the
# download loop, the wait for the consensus deflate, the sharded store index.
# #112: with WHICH 112, write lab112.patch, the lab against its #110 state
# (commit "lab110 state (start of #112)", the working tree of lab110.patch):
# large blocks checked and fallible, chunked deflate, parse-ahead batches,
# realloc in place, yield points, thread names, the second provisioning; and
# lzma-rs-lab112.patch beside it (the paged LZMA window of the vendored lzma-rs).
# components/simplego_tor/rust is copied into p4-tor/src/sgtor (and tests.rs
# into p4-tor/tests/sgtor.rs) by hand or build-desk.ps1 and is not part of a
# patch. Usage: export-patch.sh LAB OUTDIR [092|096|097|098|099|100|101|102|103|105|106|107|108|109|110|112|113|114|114.1]
set -e
lab=$1; out=$2; which=${3:-092}
case "$which" in
    092) from='^lab090 state (start of #092)'; new="crates/tor-chanmgr/src/lab.rs p4-tor/tests/clock092.rs" ;;
    096) from='^lab092 state (start of #096)'; new="" ;;
    097) from='^lab096 state (start of #097)'
         new="crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    # The #097 files are in that commit; they are named so that git sees them.
    098) from='^lab097 state (start of #098)'
         new="p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    099) from='^lab098 state (start of #099)'
         new="p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    100) from='^lab099 state (start of #100)'
         new="p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    101) from='^lab100 state (start of #101)'
         new="p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    102) from='^lab101 state (start of #102)'
         new="p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    103) from='^lab102 state (start of #103)'
         new="p4-tor/tests/store_103.rs p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    105) from='^lab103 state (start of #105)'
         new="p4-tor/tests/lend_105.rs p4-tor/tests/store_103.rs p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    106) from='^lab105 state (start of #106)'
         new="p4-tor/tests/stop_106.rs p4-tor/tests/lend_105.rs p4-tor/tests/store_103.rs p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    107) from='^lab106 state (start of #107)'
         new="p4-tor/tests/stop_106.rs p4-tor/tests/lend_105.rs p4-tor/tests/store_103.rs p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    108) from='^lab107 state (start of #108)'
         new="p4-tor/tests/stop_load_107.rs p4-tor/tests/stop_106.rs p4-tor/tests/store_103.rs p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    109) from='^lab108 state (start of #109)'
         new="crates/tor-dirmgr/src/storage/lab_pack.rs p4-tor/tests/pack_109.rs p4-tor/tests/stop_load_107.rs p4-tor/tests/stop_106.rs p4-tor/tests/store_103.rs p4-tor/tests/xz_099.rs p4-tor/tests/sha3_098.rs crates/tor-llcrypto/src/lab_prof.rs crates/tor-llcrypto/src/lab_hw.rs crates/tor-llcrypto/src/lab_hw_kat.rs crates/tor-llcrypto/src/lab_hw_kat_rsa.rs crates/tor-dirmgr/src/lab_pre.rs" ;;
    110) from='^lab109 state (start of #110)'; new="" ;;
    112) from='^lab110 state (start of #112)'; new="p4-tor/tests/provision_112.rs p4-tor/tests/lzma_window_112.rs" ;;
    113) from='^lab112 state (start of #113)'; new="p4-tor/tests/arena_113.rs" ;;
    114) from='^lab113 state (start of #114)'; new="p4-tor/tests/arena_114.rs" ;;
    114.1) from='^lab114 state (start of #114 follow-up)'; new="" ;;
    *) echo "WHICH is 092, 096, 097, 098, 099, 100, 101, 102, 103, 105, 106, 107, 108, 109, 110, 112, 113, 114 or 114.1" >&2; exit 2 ;;
esac
base=$(git -C "$lab" log --format=%H --grep="$from" -1)
test -n "$base"
if [ -n "$new" ]; then git -C "$lab" add -N $new; fi
# Cargo rewrites Cargo.lock with LF (the base has CRLF): compare without line ends;
# apply with git apply --ignore-whitespace.
git -C "$lab" diff --ignore-cr-at-eol "$base" -- crates p4-tor Cargo.toml Cargo.lock ':!p4-tor/src/sgtor' \
    ':!p4-tor/tests/sgtor.rs' > "$out/lab$which.patch"
if [ -n "$new" ]; then git -C "$lab" reset -q $new; fi
if [ "$which" = 109 ]; then
    git -C "$lab" diff --ignore-cr-at-eol "$base" -- p4-deps/lzma-rs-0.3.0 > "$out/lzma-rs-lab109.patch"
    wc -l "$out/lzma-rs-lab109.patch"
fi
if [ "$which" = 114 ]; then
    git -C "$lab" diff --ignore-cr-at-eol "$base" -- p4-deps/lzma-rs-0.3.0 > "$out/lzma-rs-lab114.patch"
    wc -l "$out/lzma-rs-lab114.patch"
fi
if [ "$which" = 112 ]; then
    git -C "$lab" diff --ignore-cr-at-eol "$base" -- p4-deps/lzma-rs-0.3.0 > "$out/lzma-rs-lab112.patch"
    wc -l "$out/lzma-rs-lab112.patch"
fi
echo "base $base"
wc -l "$out/lab$which.patch"
