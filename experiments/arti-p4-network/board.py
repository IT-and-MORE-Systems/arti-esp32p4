"""Operate the reserved COM8 factory slot. Redirect esptool identification privately."""
import argparse
import contextlib
import hashlib
import io
from pathlib import Path
import re
import sys

import esptool

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-state"))
from hardware import FILES, layout, require

RECOVERY = "211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["backup", "install", "verify", "recover"])
    parser.add_argument("private", type=Path)
    parser.add_argument("--identity-log", required=True, type=Path)
    parser.add_argument("--guard-reference", required=True, type=Path)
    parser.add_argument("--recovery", required=True, type=Path)
    parser.add_argument("--current", type=Path)
    parser.add_argument("--candidate", type=Path)
    args = parser.parse_args()
    args.private.mkdir(parents=True, exist_ok=True)
    layout(args.recovery)
    application = FILES["0x10000"]
    recovery = (args.recovery / application).read_bytes()
    require(hashlib.sha256(recovery).hexdigest() == RECOVERY, "ordinary #049 recovery")
    table = (args.recovery / FILES["0x8000"]).read_bytes()
    current = recovery
    if args.current:
        layout(args.current)
        current = (args.current / application).read_bytes()
    candidate = recovery
    if args.step == "install":
        layout(args.candidate)
        require((args.candidate / FILES["0x8000"]).read_bytes() == table, "candidate table")
        candidate = (args.candidate / application).read_bytes()
        require(0 < len(candidate) <= 0x800000, "factory bounds")
    if args.step == "backup":
        require(current == recovery, "backup requires known safe boot")
    mac = re.search(r"(?mi)^MAC:\s*([0-9a-f:]+)", args.identity_log.read_text())
    reference = args.guard_reference.read_bytes()
    require(mac and len(reference) == 0x40000, "private reference")
    backup = args.private / "guard-before.bin"
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        esp = esptool.detect_chip("COM8", 115200)
        try:
            require(esp.get_chip_description() == "ESP32-P4 (revision v1.3)", "P4 revision")
            require(bytes(esp.read_mac("BASE_MAC")).hex(":") == mac[1].lower(), "P4 identity")
            esp = esp.run_stub()
            esp.change_baud(921600)
            esptool.attach_flash(esp)
            require(esptool.detect_flash_size(esp) == "32MB", "flash size")
            require(esp.read_flash(0x8000, len(table)) == table, "installed table")
            require(esp.flash_md5sum(0x10000, len(current)) == hashlib.md5(current).hexdigest(), "installed app")
            state = esp.read_flash(0x810000, len(reference))
            require(state == reference, "Guard bytes")
            if args.step == "backup":
                with backup.open("xb") as f:
                    f.write(state)
            require(backup.read_bytes() == state, "private backup")
            if args.step in ("install", "recover"):
                esptool.write_flash(esp, [(0x10000, candidate)], flash_mode="dio", flash_freq="40m", flash_size="32MB")
                require(esp.flash_md5sum(0x10000, len(candidate)) == hashlib.md5(candidate).hexdigest(), "app readback")
                require(esp.read_flash(0x810000, len(reference)) == state, "post-write Guard")
            esp.hard_reset()
        finally:
            esp._port.close()
    print("PASS", args.step, "board, flash, table, app and 262144 Guard bytes")


if __name__ == "__main__":
    main()
