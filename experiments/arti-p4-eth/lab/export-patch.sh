#!/bin/sh
# #088: write lab088.patch (the Arti lab against its #086 state, commit
# "lab086 state (start of #088)") and lzma-rs-lab.patch (the vendored lzma-rs
# 0.3.0 against crates.io). Usage: export-patch.sh LAB OUTDIR REGISTRY_SRC
set -e
lab=$1; out=$2; reg=$3
base=$(git -C "$lab" log --format=%H --grep='^lab086 state (start of #088)' -1)
test -n "$base"
git -C "$lab" add -N p4-tor/src/bin/host-update.rs p4-tor/tests/decoders088.rs
git -C "$lab" diff "$base" -- . ':(exclude)p4-deps/lzma-rs-0.3.0' > "$out/lab088.patch"
git -C "$lab" reset -q p4-tor/src/bin/host-update.rs p4-tor/tests/decoders088.rs
( cd "$out" && rm -rf a b && mkdir -p a b && cp -r "$reg/lzma-rs-0.3.0/src" a/src && cp -r "$lab/p4-deps/lzma-rs-0.3.0/src" b/src \
  && (diff -ruN a/src b/src > lzma-rs-lab.patch || true) && rm -rf a b )
echo "base $base"
wc -l "$out/lab088.patch" "$out/lzma-rs-lab.patch"
