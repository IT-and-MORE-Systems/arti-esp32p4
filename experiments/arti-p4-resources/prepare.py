"""Prepare #025 in a new lab, then apply the #027 instrumentation and lockfile delta."""
from pathlib import Path
import shutil
import subprocess
import sys

from boards import BOARD_CHOICES, WAVESHARE

HERE = Path(__file__).resolve().parent

def write_waveshare_defaults(lab, board):
    rev = WAVESHARE[board]
    common = (HERE / "waveshare.defaults").read_text(encoding="utf-8")
    (lab / "p4-image/sdkconfig.defaults").write_text(
        common + rev.revision_defaults + f"\nCONFIG_ESP_DEFAULT_CPU_FREQ_MHZ_{rev.cpu_mhz}=y\n"
        f"CONFIG_ESPTOOLPY_FLASHFREQ_{rev.flash_mhz}M=y\n",
        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--board", choices=BOARD_CHOICES, default="guition")
    parser.add_argument("--source", help="local pinned Arti mirror")
    args = parser.parse_args()
    command = [sys.executable, HERE.parent / "arti-p4-device/prepare.py", args.destination]
    if args.source:
        command.extend(["--source", args.source])
    subprocess.run(command, check=True)
    patch = (HERE / "resources.patch").read_text(encoding="utf-8").encode("utf-8")
    subprocess.run(["git", "apply", "--whitespace=error", "-"], cwd=args.destination, input=patch, check=True)
    shutil.copyfile(HERE / "workload_host.rs", args.destination / "p4-runtime-probe/tests/workload_host.rs")
    if args.board in WAVESHARE:
        patch = (HERE / "waveshare.patch").read_text(encoding="utf-8").encode("utf-8")
        subprocess.run(["git", "apply", "--whitespace=error", "-"], cwd=args.destination, input=patch, check=True)
        write_waveshare_defaults(args.destination, args.board)
