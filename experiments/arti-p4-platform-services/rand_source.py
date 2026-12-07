"""Reproduce the target-only no-fork cfg from the locked upstream crate."""
import hashlib
import os
from pathlib import Path
import tarfile

SHA256 = "e058c7de0b26af77780c769414d6257830bb240f3c38477dbc2c16e5f54d6d4c"

def prepare_rand(lab):
    cache = Path(os.environ.get("CARGO_HOME", Path.home()/".cargo"))/"registry/cache"
    archive, = cache.glob("*/rand-0.8.8.crate")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("rand archive identity")
    dest = lab/"p4-deps"
    if (dest/"rand-0.8.8").exists():
        raise ValueError("unexpected existing rand overlay")
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    path = dest/"rand-0.8.8/src/rngs/adapter/reseeding.rs"
    old = 'all(unix, not(target_os = "emscripten"))'
    source = path.read_text()
    if source.count(old) != 2:
        raise ValueError("rand fork module cfg")
    path.write_text(source.replace(old, 'all(unix, not(any(target_os = "emscripten", target_os = "espidf")))'), newline="\n")
