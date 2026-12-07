"""Install the checksum-pinned registry archive, including its bundled notices."""
from pathlib import Path
import hashlib
import os
import tarfile

SHA256 = "a4689e6c2294d81e88dc6261c768b63bc4fcdb852be6d1352498b114f61383b7"

def prepare(lab):
    cache = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")) / "registry/cache"
    archive = next(p for p in cache.glob("*/ring-0.17.14.crate")
                   if hashlib.sha256(p.read_bytes()).hexdigest() == SHA256)
    with tarfile.open(archive) as source:
        source.extractall(lab / "p4-deps", filter="data")
    header = lab / "p4-deps/ring-0.17.14/include/ring-core/target.h"
    data = header.read_bytes()
    marker = b'#else\n#error "Unknown target CPU"'
    if data.count(marker) != 1:
        raise ValueError("unexpected ring target header")
    header.write_bytes(data.replace(marker, b"#elif defined(__riscv) && __riscv_xlen == 32\n#define OPENSSL_32_BIT\n" + marker))
