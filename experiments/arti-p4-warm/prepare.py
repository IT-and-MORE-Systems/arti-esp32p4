"""Compose the #084 directory-update Tor lab (LAB ONLY).

Inputs are the same as for arti-p4-bootstrap/prepare.py:
  base   a verified #049 source checkout
  hosted a #078 lab (arti-p4-network/hosted78/generate.py)
  lab    a fresh destination

Steps: the #080 live Tor lab (arti-p4-bootstrap/prepare.py), then warm.patch (#082) and
warm084.patch (#084) on top of it. warm.patch adds:
  - Arti features vanguards and compression (zstd, xz) on the board client,
  - the durable Guard state on the live GuardMgr (lab-durable, commit before use),
  - directory export/preload in the RAM store (lab_snapshot) and two flash slots,
  - the link gate, observation counters and the host twin (host-warm),
  - the 32 MiB partition table with tor_dir, the flash owner task and
    opt-level 3 for hot crates.
warm084.patch adds:
  - the consensus diff digest fix (the signed part runs through "directory-signature "),
  - documents as locators into flash slots (SGTDIR03), chunked downloads with
    retryable out-of-memory errors, deflate-only requests, 2 KiB flash pieces,
  - reads of cached microdescriptors in flash order, the forced full download
    switch, the update watcher, esp_reset_reason, and a heap profile (dhat) feature
    on the host twin.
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
    for patch in ("warm.patch", "warm084.patch"):
        subprocess.run(["git", "apply", "--whitespace=nowarn", str(HERE / patch)], cwd=lab, check=True)
    shutil.copyfile(HERE / "build-tor.ps1", lab / "build-tor.ps1")
    print("Prepared directory-update Tor workspace", lab)


if __name__ == "__main__":
    main()
