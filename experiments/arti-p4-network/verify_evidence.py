"""Verify published artifacts and replay device results without hardware or network."""
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
from replay import validate
from test_replay import concurrent_dma_free, fatal_controls, resource_controls, run as negative_controls

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"

def main():
    manifest = json.loads((EVIDENCE / "manifest.json").read_text())
    for name, digest in manifest["files"].items():
        if hashlib.sha256((EVIDENCE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"unmatched evidence file {name}")
    for profile, entries in manifest["profiles"].items():
        with zipfile.ZipFile(EVIDENCE / (profile + ".zip")) as archive:
            if set(archive.namelist()) != set(entries):
                raise ValueError(f"unmatched archive inventory {profile}")
            for name, digest in entries.items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise ValueError(f"unmatched {profile}/{name}")
    if "review_profiles" in manifest:
        with zipfile.ZipFile(EVIDENCE / "review-builds.zip") as archive:
            for profile, entries in manifest["review_profiles"].items():
                for name, digest in entries.items():
                    if hashlib.sha256(archive.read(profile + "/" + name)).hexdigest() != digest:
                        raise ValueError(f"unmatched review artifact {profile}/{name}")
                app = archive.read(profile + "/arti_runtime_probe.bin")
                if app[0xb0:0xd0] != bytes.fromhex(entries["arti_runtime_probe.elf"]):
                    raise ValueError(f"review ELF/app mismatch {profile}")
    with tempfile.TemporaryDirectory() as root:
        for profile in manifest["profiles"]:
            with zipfile.ZipFile(EVIDENCE / (profile + ".zip")) as archive:
                for name in ("arti_runtime_probe.bin", "arti_runtime_probe.elf"):
                    archive.extract(name, Path(root) / profile)
        for label, (profile, case) in manifest["runs"].items():
            result = validate(Path(root) / profile, (EVIDENCE / (label + ".uart")).read_bytes(), case)
            print(label, result["outcome"])
        for label, (profile, case) in manifest.get("review_runs", {}).items():
            folder = Path(root) / ("review-" + profile)
            folder.mkdir(exist_ok=True)
            with zipfile.ZipFile(EVIDENCE / "review-builds.zip") as archive:
                for name in ("arti_runtime_probe.bin", "arti_runtime_probe.elf"):
                    (folder / name).write_bytes(archive.read(profile + "/" + name))
            result = validate(folder, (EVIDENCE / (label + ".uart")).read_bytes(), case)
            print(label, result["outcome"])
        for label, (profile, rc, count) in manifest["early_attempts"].items():
            case = {("task",33,1):"early-tls-deadline", ("progress",32,0):"early-tcp-error",
                    ("progress",57,1):"early-pending-error", ("measured",33,1):"early-link-deadline"}[profile,rc,count]
            result = validate(Path(root) / profile, (EVIDENCE / (label + ".uart")).read_bytes(), case)
            print(label, result["outcome"])
        resource_controls(Path(root) / "progress", (EVIDENCE / "positive.uart").read_bytes(), "positive")
        resource_controls(Path(root) / "measured", (EVIDENCE / "channel-loss.uart").read_bytes(), "channel-loss-timeout")
        concurrent_dma_free(Path(root) / "measured", (EVIDENCE / "channel-loss.uart").read_bytes())
        fatal_controls(Path(root) / "fault", (EVIDENCE / "fault.uart").read_bytes())
        negative_controls(Path(root) / "progress", EVIDENCE / "positive.uart", EVIDENCE / "identity.uart")

if __name__ == "__main__":
    main()
