"""Apply #043 to a verified #039 tree and verify all prepared source inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "provenance"))
from verify import prepared_digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--from-prepared", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    lab = args.lab.resolve()
    manifest = json.loads((HERE / "manifest.json").read_text())
    for name, digest in manifest["overlay"].items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"source mismatch: {name}")
    if not args.verify_only:
        base = [sys.executable, "-B", HERE.parent / "arti-p4-gate/prepare.py", lab]
        if args.from_prepared:
            base.append("--verify-only")
        elif args.source:
            base.extend(["--source", args.source])
        subprocess.run(base, check=True)
        subprocess.run(["git", "apply", "--whitespace=error", HERE / "session.patch"], cwd=lab, check=True)
        shutil.copytree(HERE / "files", lab, dirs_exist_ok=True)
    actual = prepared_digest(lab)
    if actual != manifest["prepared"]:
        raise ValueError(f"prepared digest mismatch: {actual}")
    print(actual)


if __name__ == "__main__":
    main()
