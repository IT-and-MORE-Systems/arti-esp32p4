"""Operate COM8 for #092 (LAB ONLY): the headless desk image (core, Tor,
Ethernet, own clock), with the unchanged #086 partition table.

Kept and checked at every step: nvs_keep (the old nvs, 0x9000) and phy_init
(0xf000) against a private copy. The SimpleGo core's NVS (0x1850000, 1 MiB)
holds the contacts and changes while the image runs: every step checks that
the step itself leaves it unchanged (read before and after). Not touched:
eFuses, Secure Boot, flash encryption, the C6 firmware, COM14. Normal app
flash only, never a full chip erase.

Steps
  backup   once: copy nvs_keep, phy_init, the core's NVS, tor_state and
           tor_dir (before #092) into PRIVATE (refuses to overwrite)
  install  write the candidate partition table (0x8000) and app (0x10000)
  erase    erase tor_state and/or tor_dir (explicit; for a cold start)
  dirsave  #113: copy tor_dir (the stored directory only) into
           PRIVATE/tor-dir-TAG.bin (refuses to overwrite); no reset: the board
           stays in its ROM bootloader (no boot), for an install right after
  dirrestore  #113: write a stored directory copy (--from, a 16 MiB file in
           the private lab area) to tor_dir, and nothing else: the board's
           partition table must name tor_dir at its offset; tor_state, the
           core's NVS, nvs_keep and phy_init are checked unchanged. Its reset
           boots the installed image (a warm boot, booked by the runner)
  verify   check identity, table, app and the protected regions

Every step checks the chip (ESP32-P4 v1.3), the private base MAC and 32 MiB
flash first. Identification output goes to the private folder only.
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
         "0x10000": "sg_desk_device.bin"}
ELF = "sg_desk_device.elf"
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
    p.add_argument("step", choices=["backup", "install", "erase", "verify", "dirsave", "dirrestore"])
    p.add_argument("private", type=Path)
    p.add_argument("--identity-log", required=True, type=Path)
    p.add_argument("--candidate", type=Path)
    p.add_argument("--state", action="store_true", help="erase: tor_state")
    p.add_argument("--dir", action="store_true", help="erase: tor_dir")
    p.add_argument("--tag", help="backup: only the core's NVS, as core-nvs-TAG.bin; dirsave: the copy's name")
    p.add_argument("--from", dest="source", type=Path, help="dirrestore: the stored directory copy")
    p.add_argument("--hold", action="store_true",
                   help="#114 follow-up: no reset at the end (the board stays in the ROM loader, no app boot)")
    a = p.parse_args()
    a.private.mkdir(parents=True, exist_ok=True)
    mac = re.search(r"(?mi)^MAC:\s*([0-9a-f:]+)", a.identity_log.read_text())
    require(mac, "private reference")
    table = app = None
    if a.candidate:
        table, app = layout(a.candidate)
    protected = a.private / "protected-before.bin"
    restore = None
    if a.step == "dirsave":
        require(a.tag and re.fullmatch(r"[a-z0-9-]+", a.tag), "dirsave needs --tag")
    if a.step == "dirrestore":
        # #113: only a copy from the private lab area, exactly the partition's size.
        require(a.source is not None, "dirrestore needs --from")
        src = a.source.resolve()
        require("SimpleGo-private" in src.parts, "the copy must be in the private lab area")
        restore = src.read_bytes()
        require(len(restore) == DIR[1], "the copy is not 16 MiB")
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
            core = esp.flash_md5sum(*CORE_NVS)
            if a.step == "backup" and a.tag:
                with (a.private / f"core-nvs-{a.tag}.bin").open("xb") as f:
                    f.write(esp.read_flash(*CORE_NVS))
            elif a.step == "backup":
                with (a.private / "core-nvs-before-092.bin").open("xb") as f:
                    f.write(esp.read_flash(*CORE_NVS))
                with (a.private / "tor-state-before-092.bin").open("xb") as f:
                    f.write(esp.read_flash(*STATE))
                with (a.private / "tor-dir-before-092.bin").open("xb") as f:
                    f.write(esp.read_flash(*DIR))
            require(protected.read_bytes() == regions, "nvs_keep/phy_init differ from the private backup")
            state_ref = esp.flash_md5sum(*STATE)
            if a.step == "dirsave":
                with (a.private / f"tor-dir-{a.tag}.bin").open("xb") as f:
                    f.write(esp.read_flash(*DIR))
            if a.step == "dirrestore":
                # The board's own table must have tor_dir (type data, subtype 0x40) where we write.
                table_now = esp.read_flash(0x8000, 32 * len(PARTS))
                entry = struct.unpack_from("<HBBII16sI", table_now, 32 * 4)
                require(entry[:5] == (0x50aa, 1, 0x40, DIR[0], DIR[1]) and entry[5].rstrip(b"\0") == b"tor_dir",
                        "the board's table has no tor_dir at its offset")
                esptool.write_flash(esp, [(DIR[0], restore)], flash_mode="dio", flash_freq="40m", flash_size="32MB")
                require(esp.flash_md5sum(*DIR) == hashlib.md5(restore).hexdigest(), "restored tor_dir")
            # The core writes its NVS while it runs: this step must leave it as it found it.
            core_ref = core
            if a.step == "install":
                require(table is not None, "install needs --candidate")
                esptool.write_flash(esp, [(0x8000, table), (0x10000, app)],
                                    flash_mode="dio", flash_freq="40m", flash_size="32MB")
            if a.step == "erase":
                require(a.state or a.dir, "erase needs --state and/or --dir")
                for flag, (o, n) in ((a.state, STATE), (a.dir, DIR)):
                    if flag:
                        esptool.erase_region(esp, o, n)
                        require(esp.flash_md5sum(o, n) == hashlib.md5(b"\xff" * n).hexdigest(), f"blank {o:#x}")
            if table is not None:
                require(esp.read_flash(0x8000, len(table)) == table, "installed table")
                require(esp.flash_md5sum(0x10000, len(app)) == hashlib.md5(app).hexdigest(), "installed app")
            after = b"".join(esp.read_flash(o, n) for o, n in PROTECTED)
            require(after == regions, "nvs_keep/phy_init changed")
            require(esp.flash_md5sum(*CORE_NVS) == core_ref, "core NVS changed")
            require(esp.flash_md5sum(*STATE) == state_ref, "tor_state changed")
            if a.step != "dirsave" and not a.hold:
                esp.hard_reset()
        finally:
            esp._port.close()
    print("PASS", a.step, "identity, 32 MiB flash, nvs_keep, phy_init and the core NVS unchanged")


if __name__ == "__main__":
    main()
