"""Compose the #082 warm-start Tor lab (LAB ONLY).

Inputs are the same as for arti-p4-bootstrap/prepare.py:
  base   a verified #049 source checkout
  hosted a #078 lab (arti-p4-network/hosted78/generate.py)
  lab    a fresh destination

Steps: the #080 live Tor lab (arti-p4-bootstrap/prepare.py), then warm.patch on
top of it. warm.patch adds:
  - Arti features vanguards and compression (zstd, xz) on the board client,
  - the durable Guard state on the live GuardMgr (lab-durable, commit before use),
  - directory export/preload in the RAM store (lab_snapshot) and two flash slots,
  - the link gate, observation counters and the host twin (host-warm),
  - the 32 MiB partition table with tor_dir, the flash owner task and
    opt-level 3 for hot crates.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BOOTSTRAP = HERE.parent / "arti-p4-bootstrap"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base", type=Path)
    parser.add_argument("hosted", type=Path)
    parser.add_argument("lab", type=Path)
    a = parser.parse_args()
    lab = a.lab.resolve()
    subprocess.run([sys.executable, "-B", str(BOOTSTRAP / "prepare.py"), str(a.base), str(a.hosted), str(lab)],
                   check=True)
    subprocess.run(["git", "apply", "--whitespace=nowarn", str(HERE / "warm.patch")], cwd=lab, check=True)
    shutil.copyfile(HERE / "build-tor.ps1", lab / "build-tor.ps1")
    print("Prepared warm-start Tor workspace", lab)


if __name__ == "__main__":
    main()
