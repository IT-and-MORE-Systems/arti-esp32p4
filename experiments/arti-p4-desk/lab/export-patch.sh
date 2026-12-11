#!/bin/sh
# #092: write lab092.patch, the Arti lab against its #090 state (commit
# "lab090 state (start of #092)", the working tree of lab090.patch).
# components/simplego_tor/rust is copied into p4-tor/src/sgtor by build-desk.ps1
# and is not part of the patch. Usage: export-patch.sh LAB OUTDIR
set -e
lab=$1; out=$2
base=$(git -C "$lab" log --format=%H --grep='^lab090 state (start of #092)' -1)
test -n "$base"
new="crates/tor-chanmgr/src/lab.rs p4-tor/tests/clock092.rs"
git -C "$lab" add -N $new
# Cargo rewrites Cargo.lock with LF (the base has CRLF): compare without line ends;
# apply with git apply --ignore-whitespace.
git -C "$lab" diff --ignore-cr-at-eol "$base" -- crates p4-tor Cargo.toml Cargo.lock ':!p4-tor/src/sgtor' > "$out/lab092.patch"
git -C "$lab" reset -q $new
echo "base $base"
wc -l "$out/lab092.patch"
