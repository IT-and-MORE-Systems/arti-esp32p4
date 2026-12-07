"""Compose #052 into a new workspace from a verified #049 source checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from ring_source import prepare as prepare_ring

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "provenance"))
from verify import prepared_digest

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("lab", type=Path)
    args = parser.parse_args()
    base, lab = args.base.resolve(), args.lab.resolve()
    if lab.exists() or base in lab.parents:
        raise ValueError("destination must be a fresh sibling")
    accepted = json.loads((HERE.parent / "arti-p4-platform-services/manifest.json").read_text())["prepared"]
    if prepared_digest(base) != accepted:
        raise ValueError("base does not match #049")
    subprocess.run(["git","clone","--quiet","--no-hardlinks",str(base),str(lab)], check=True)
    names = subprocess.check_output(["git","ls-files","-z"], cwd=base).decode().strip("\0").split("\0")
    for name in names:
        if (base / name).is_file():
            shutil.copyfile(base / name, lab / name)
    for name in ("crates", "p4-deps", "p4-image", "p4-runtime-probe"):
        shutil.copytree(base / name, lab / name, dirs_exist_ok=True)
    if prepared_digest(lab) != accepted:
        raise ValueError("base copy differs")
    prepare_ring(lab)
    subprocess.run(["git","apply","--whitespace=error", HERE / "network.patch"],cwd=lab,check=True)
    # All overlay inputs are text. Match Git's repository bytes on Windows too.
    overlay = HERE / "files"
    for source in sorted(overlay.rglob("*")):
        if source.is_file():
            dest = lab / source.relative_to(overlay)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
    with (lab / "p4-image/sdkconfig.defaults").open("ab") as out:
        out.write((HERE / "sdkconfig.network").read_bytes().replace(b"\r\n", b"\n"))
    print("Prepared network workspace", lab)

if __name__ == "__main__":
    main()
