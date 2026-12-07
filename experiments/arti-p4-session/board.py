"""Verify the Waveshare board and preserve the existing fixture before migration."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-state"))
from hardware import FILES, capture, layout, require

PREVIOUS = "c94b742f1a6974656d8600065b15f53fc0536f973db1bad1ada3dc56fedebd0b"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def esp(out, name, *args):
    log = out / (name + ".log")
    with log.open("xb") as stream:
        subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32p4", "-p", "COM8",
                        "-b", "921600", "--after", "no-reset", *args],
                       stdout=stream, stderr=subprocess.STDOUT, check=True)
    return log.read_text(errors="replace")


def check_mode(image, mode):
    from elftools.elf.elffile import ELFFile
    with (image / "arti_runtime_probe.elf").open("rb") as stream:
        elf = ELFFile(stream)
        symbol, = elf.get_section_by_name(".symtab").get_symbol_by_name("state_writer_image")
        section = elf.get_section(symbol["st_shndx"])
        offset = symbol["st_value"] - section["sh_addr"]
        code = section.data()[offset:offset + symbol["st_size"]]
    # RV32 compressed li a0,0/1 followed by ret in these pinned IDF builds.
    require(code == bytes.fromhex("05458280" if mode == "migrate" else "01458280"), "image mode")


def identify(out, image):
    layout(image)
    require("ESP32-P4 (revision v1.3)" in esp(out, "chip", "chip-id"), "chip revision")
    require("Detected flash size: 32MB" in esp(out, "flash", "flash-id"), "flash size")
    esp(out, "partition-table", "verify-flash", "0x8000", image / FILES["0x8000"])


def preserve(out, image):
    require(digest(image / FILES["0x10000"]) == PREVIOUS, "previous image identity")
    esp(out, "previous-app", "verify-flash", "0x10000", image / FILES["0x10000"])
    backup = out / "private-tor-state.bin"
    esp(out, "read-state", "read-flash", "0x810000", "0x40000", backup)
    require(backup.stat().st_size == 0x40000, "partition length")
    esp(out, "verify-state", "verify-flash", "0x810000", backup)
    (out / "private-tor-state.sha256").write_text(digest(backup) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["preserve", "migrate", "ordinary"])
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    image, out = args.image.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if args.mode != "preserve":
        check_mode(image, args.mode)
    identify(out, image)
    if args.mode == "preserve":
        preserve(out, image)
        return
    if args.mode == "migrate":
        backup = args.backup / "private-tor-state.bin"
        require(backup.stat().st_size == 0x40000 and digest(backup) ==
                (args.backup / "private-tor-state.sha256").read_text().strip(), "backup identity")
        esp(out, "current-state", "verify-flash", "0x810000", backup)
    desc = layout(image)
    log = esp(out, "install", "write-flash", *desc["write_flash_args"], "0x10000", image / FILES["0x10000"])
    require("Hash of data verified" in log, "app verification")
    capture(out / "serial.raw")


if __name__ == "__main__":
    main()
