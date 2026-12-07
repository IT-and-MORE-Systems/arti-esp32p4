"""Prepare the separate durable-state lab from the verified smaller SQLite tree."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0,str(REPO/"provenance"))
from verify import prepared_digest


def verify(lab, manifest):
    if prepared_digest(lab) != manifest["prepared"]:
        raise ValueError("durable prepared-tree digest mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--source", help="pinned local upstream mirror")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    lab = args.lab.resolve()
    manifest = json.loads((HERE/"manifest.json").read_text())
    for name, digest in manifest["overlay"].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    if not args.verify_only:
        cmd = [sys.executable,"-B",HERE.parent/"arti-p4-resources/prepare.py",lab,"--board","waveshare-pre3"]
        if args.source:
            cmd.extend(["--source",args.source])
        subprocess.run(cmd,check=True)
        for patch in [HERE.parent/"sqlite-footprint/no-fts-rtree.patch", HERE/"state.patch"]:
            subprocess.run(["git","apply","--whitespace=error",patch],cwd=lab,check=True)
            if patch.name == "no-fts-rtree.patch":
                subprocess.run([sys.executable,"-B",REPO/"provenance/verify.py","--lab",lab,
                                "--board","waveshare-pre3","--sqlite-footprint"],check=True)
        shutil.copytree(HERE/"files",lab,dirs_exist_ok=True)
    verify(lab,manifest)
    print(manifest["prepared"])


if __name__ == "__main__":
    main()
