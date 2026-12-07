"""Verify published artifacts and replay device results without hardware or network."""
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
from replay import validate
from test_replay import run as negative_controls

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"

def main():
    manifest = json.loads((EVIDENCE / "manifest.json").read_text())
    for name, digest in manifest["files"].items():
        if hashlib.sha256((EVIDENCE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"unmatched evidence file {name}")
    with tempfile.TemporaryDirectory() as root:
        for profile in manifest["profiles"]:
            with zipfile.ZipFile(EVIDENCE / (profile + ".zip")) as archive:
                for name in ("arti_runtime_probe.bin", "arti_runtime_probe.elf"):
                    archive.extract(name, Path(root) / profile)
        for label, (profile, case) in manifest["runs"].items():
            result = validate(Path(root) / profile, (EVIDENCE / (label + ".uart")).read_bytes(), case)
            print(label, result["outcome"])
        for label, (profile, rc, count) in manifest["early_attempts"].items():
            data = (EVIDENCE / (label + ".uart")).read_bytes().splitlines()
            rows = [json.loads(line.removeprefix(b"SG27 ")) for line in data if line.startswith((b"{", b"SG27 {"))]
            elf = (Path(root) / profile / "arti_runtime_probe.elf").read_bytes()
            if (rows[0].get("boot_elf") != hashlib.sha256(elf).hexdigest()
                    or rows[-1] != dict(event="result", status="FAIL", rc=rc, alloc_fail=0)
                    or sum(r.get("event") == "tcp_us" for r in rows) != count
                    or any(r.get("event") == "CHANNEL_AUTHENTICATED" for r in rows)):
                raise ValueError(f"unmatched early attempt {label}")
            print(label, "observed failure", rc)
        negative_controls(Path(root) / "progress", EVIDENCE / "positive.uart", EVIDENCE / "identity.uart")

if __name__ == "__main__":
    main()
