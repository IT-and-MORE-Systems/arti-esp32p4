"""Independently verify the #055 build bundle without a board or toolchain."""
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from verify_config import verify

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    manifest = json.loads((HERE / "manifest.json").read_bytes())
    for name, digest in manifest["files"].items():
        if sha((HERE / name).read_bytes()) != digest:
            raise ValueError(f"unmatched file {name}")
    with zipfile.ZipFile(HERE / "targets.zip") as archive, tempfile.TemporaryDirectory() as temp:
        expected = manifest["members"]
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("archive inventory")
        for name, digest in expected.items():
            if sha(archive.read(name)) != digest:
                raise ValueError(f"unmatched archive member {name}")
        lock = Path(temp, "dependencies.lock")
        lock.write_bytes(archive.read("dependencies.lock"))
        for profile in ("underlay", "channel", "fault"):
            prefix = profile + "/"
            elf = expected[prefix + "arti_runtime_probe.elf"]
            app = archive.read(prefix + "arti_runtime_probe.bin")
            routing = json.loads(archive.read(prefix + "routing.json"))
            if app[0xb0:0xd0] != bytes.fromhex(elf) or routing["elf_sha256"] != elf or routing["profile"] != profile:
                raise ValueError(f"mismatched {profile} ELF, application or routing audit")
            config = Path(temp, profile + ".config")
            config.write_bytes(archive.read(prefix + "sdkconfig"))
            verify(config, lock)
            print(profile, len(app), "app bytes", sha(app), "ELF", elf)

if __name__ == "__main__":
    main()
