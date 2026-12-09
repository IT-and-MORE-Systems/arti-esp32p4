"""Operate COM8 for #086 (LAB ONLY): the SimpleGo device image (board082.py
with the #086 table).

The #082 layout plus the SimpleGo core's own NVS (label "nvs", 1 MiB at
0x1850000). The original nvs region (0x9000-0xefff) keeps its bytes under the
label nvs_keep (nothing mounts it), phy_init stays. tor_state and tor_dir keep
their offsets, so the warm start of #084 still works. Not touched: eFuses,
Secure Boot, flash encryption, the C6 firmware, COM14, nvs_keep, phy_init.
Normal app flash only, never a full chip erase.

Steps
  backup   read nvs, phy_init and tor_state once into PRIVATE (refuses to
           overwrite); tor_state must equal the existing private Guard backup
  install  write the candidate partition table (0x8000) and app (0x10000)
  erase    erase tor_state, tor_dir and/or the core's NVS (explicit)
  verify   check identity, table, app and the protected regions

Every step checks the chip (ESP32-P4 v1.3), the private base MAC and 32 MiB
flash first, and ends by checking nvs and phy_init against the private backup.
Identification output goes to the private folder only.
"""
import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import sys

import esptool

FILES = {"0x2000": "bootloader/bootloader.bin", "0x8000": "partition_table/partition-table.bin",
         "0x10000": "sg_tor_device.bin"}
ELF = "sg_tor_device.elf"
PARTS = [(1, 2, 0x9000, 0x6000, b"nvs_keep"), (1, 1, 0xf000, 0x1000, b"phy_init"),
         (0, 0, 0x10000, 0x800000, b"factory"), (1, 2, 0x810000, 0x40000, b"tor_state"),
         (1, 0x40, 0x850000, 0x1000000, b"tor_dir"), (1, 2, 0x1850000, 0x100000, b"nvs")]
PROTECTED = [(0x9000, 0x6000), (0xf000, 0x1000)]
STATE = (0x810000, 0x40000)
DIR = (0x850000, 0x1000000)
CORE_NVS = (0x1850000, 0x100000)


def require(condition, message):
    if not condition:
        raise SystemExit(f"FAIL {message}")


def layout(image):
    desc = json.loads((image / "flasher_args.json").read_text())
    require(desc["flash_files"] == FILES, "unexpected flash layout")
    require(desc["write_flash_args"] == ["--flash-mode", "dio", "--flash-size", "32MB", "--flash-freq", "40m"],
            "unexpected flash settings")
    table = (image / FILES["0x8000"]).read_bytes()
    for i, expected in enumerate(PARTS):
        magic, kind, subtype, offset, length, name, flags = struct.unpack_from("<HBBII16sI", table, 32 * i)
        require(magic == 0x50aa and flags == 0 and
                (kind, subtype, offset, length, name.rstrip(b"\0")) == expected, f"partition {i} mismatch")
    n = 32 * len(PARTS)
    require(table[n:n + 16] == b"\xeb\xeb" + b"\xff" * 14 and
            table[n + 16:n + 32] == hashlib.md5(table[:n]).digest() and set(table[n + 32:]) == {255},
            "table checksum/end")
    app = (image / FILES["0x10000"]).read_bytes()
    elf = hashlib.sha256((image / ELF).read_bytes()).digest()
    require(0 < len(app) <= PARTS[2][3] and app[0xb0:0xd0] == elf, "app/ELF mismatch")
    return table, app


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["backup", "install", "erase", "verify"])
    p.add_argument("private", type=Path)
    p.add_argument("--identity-log", required=True, type=Path)
    p.add_argument("--guard-reference", required=True, type=Path)
    p.add_argument("--candidate", type=Path)
    p.add_argument("--state", action="store_true", help="erase: tor_state")
    p.add_argument("--dir", action="store_true", help="erase: tor_dir")
    p.add_argument("--core-nvs", action="store_true", help="erase: the SimpleGo core's NVS")
    a = p.parse_args()
    a.private.mkdir(parents=True, exist_ok=True)
    mac = re.search(r"(?mi)^MAC:\s*([0-9a-f:]+)", a.identity_log.read_text())
    reference = a.guard_reference.read_bytes()
    require(mac and len(reference) == STATE[1], "private reference")
    table = app = None
    if a.candidate:
        table, app = layout(a.candidate)
    protected = a.private / "protected-before.bin"
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        esp = esptool.detect_chip("COM8", 115200)
        try:
            require(esp.get_chip_description() == "ESP32-P4 (revision v1.3)", "P4 revision")
            require(bytes(esp.read_mac("BASE_MAC")).hex(":") == mac[1].lower(), "P4 identity")
            esp = esp.run_stub()
            esp.change_baud(921600)
            esptool.attach_flash(esp)
            require(esptool.detect_flash_size(esp) == "32MB", "flash size")
            regions = b"".join(esp.read_flash(o, n) for o, n in PROTECTED)
            if a.step == "backup":
                state = esp.read_flash(*STATE)
                require(state == reference, "tor_state differs from the private Guard backup")
                with protected.open("xb") as f:
                    f.write(regions)
            require(protected.read_bytes() == regions, "nvs/phy_init differ from the private backup")
            if a.step == "install":
                require(table is not None, "install needs --candidate")
                esptool.write_flash(esp, [(0x8000, table), (0x10000, app)],
                                    flash_mode="dio", flash_freq="40m", flash_size="32MB")
            if a.step == "erase":
                require(a.state or a.dir or a.core_nvs, "erase needs --state, --dir and/or --core-nvs")
                for flag, (o, n) in ((a.state, STATE), (a.dir, DIR), (a.core_nvs, CORE_NVS)):
                    if flag:
                        esptool.erase_region(esp, o, n)
                        require(esp.flash_md5sum(o, n) == hashlib.md5(b"\xff" * n).hexdigest(), f"blank {o:#x}")
            if table is not None:
                require(esp.read_flash(0x8000, len(table)) == table, "installed table")
                require(esp.flash_md5sum(0x10000, len(app)) == hashlib.md5(app).hexdigest(), "installed app")
            after = b"".join(esp.read_flash(o, n) for o, n in PROTECTED)
            require(after == regions, "nvs_keep/phy_init changed")
            esp.hard_reset()
        finally:
            esp._port.close()
    print("PASS", a.step, "identity, 32 MiB flash, nvs_keep and phy_init unchanged")


if __name__ == "__main__":
    main()
