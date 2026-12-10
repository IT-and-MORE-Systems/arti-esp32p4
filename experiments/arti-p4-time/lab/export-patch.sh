#!/bin/sh
# #090: write lab090.patch, the Arti lab against its #088 state (commit
# "lab088 state (start of #090)", the working tree of lab088.patch and the
# vendored lzma-rs of #088). Usage: export-patch.sh LAB OUTDIR
set -e
lab=$1; out=$2
base=$(git -C "$lab" log --format=%H --grep='^lab088 state (start of #090)' -1)
test -n "$base"
new="p4-tor/src/clock.rs p4-tor/src/timesync.rs p4-tor/src/bin/host-time.rs p4-tor/tests/clock090.rs p4-tor/tests/decoders090.rs"
git -C "$lab" add -N $new
# Cargo rewrites Cargo.lock with LF (the base has CRLF): compare without line ends;
# apply with git apply --ignore-whitespace.
git -C "$lab" diff --ignore-cr-at-eol "$base" -- crates p4-tor Cargo.toml Cargo.lock > "$out/lab090.patch"
git -C "$lab" reset -q $new
echo "base $base"
wc -l "$out/lab090.patch"
