"""Compose the #080 live Tor lab (LAB ONLY).

Inputs:
  base   a verified #049 source checkout (as for arti-p4-network/prepare.py)
  hosted a #078 lab made by arti-p4-network/hosted78/generate.py; its p4-image
         (with the Hosted fix overlay) is the starting point of p4-tor-image
  lab    a fresh destination

Steps: the #052 network workspace, then bootstrap.patch (Arti lab features
lab-live and lab-compact-cache, the relay mode of the p4-network stream
provider, the p4-tor crate), then tor-image.patch on a copy of the #078 image.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
NETWORK = HERE.parent / "arti-p4-network"


def key(line):
    line = line.strip()
    if line.startswith("# CONFIG_") and line.endswith(" is not set"):
        return line[2:-11]
    return line.split("=", 1)[0] if line.startswith("CONFIG_") else None


def overlay(config, delta):
    """Replace each option named in delta; every option must occur exactly once."""
    lines = config.split("\n")
    for want in delta.read_text().splitlines():
        if key(want) is None:
            continue
        hits = [i for i, line in enumerate(lines) if key(line) == key(want)]
        if len(hits) != 1:
            raise ValueError(f"{delta.name}: {key(want)} occurs {len(hits)} times")
        lines[hits[0]] = want
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base", type=Path)
    parser.add_argument("hosted", type=Path)
    parser.add_argument("lab", type=Path)
    a = parser.parse_args()
    lab = a.lab.resolve()
    subprocess.run([sys.executable, "-B", str(NETWORK / "prepare.py"), str(a.base), str(lab)], check=True)
    subprocess.run(["git", "apply", "--whitespace=error", str(HERE / "bootstrap.patch")], cwd=lab, check=True)
    image = lab / "p4-tor-image"
    shutil.copytree(a.hosted.resolve() / "p4-image", image,
                    ignore=shutil.ignore_patterns("build", "idf-*", "sdkconfig", "sdkconfig.old"))
    subprocess.run(["git", "apply", "--unsafe-paths", f"--directory={image.relative_to(lab).as_posix()}",
                    "--whitespace=nowarn", str(HERE / "tor-image.patch")], cwd=lab, check=True)
    config = (a.hosted.resolve() / "sdkconfig-fix").read_text().replace("\r\n", "\n")
    for profile in ("tor", "torwnd"):
        config = overlay(config, HERE / f"sdkconfig.{profile}")
        (lab / f"sdkconfig-{profile}").write_text(config, newline="\n")
    shutil.copyfile(HERE / "build-tor.ps1", lab / "build-tor.ps1")
    print("Prepared live Tor workspace", lab)


if __name__ == "__main__":
    main()
