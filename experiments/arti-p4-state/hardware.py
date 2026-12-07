"""Identify COM8, exercise one reset phase, or replay a recorded phase without a port."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import time

FILES = {"0x2000": "bootloader/bootloader.bin", "0x8000": "partition_table/partition-table.bin",
         "0x10000": "arti_runtime_probe.bin"}
PARTS = [(1, 2, 0x9000, 0x6000, b"nvs"), (1, 1, 0xf000, 0x1000, b"phy_init"),
         (0, 0, 0x10000, 0x400000, b"factory"), (1, 2, 0x810000, 0x40000, b"tor_state")]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def layout(image):
    desc = json.loads((image / "flasher_args.json").read_text())
    require(desc["flash_files"] == FILES, "unexpected flash layout")
    require(desc["write_flash_args"] == ["--flash-mode", "dio", "--flash-size", "32MB", "--flash-freq", "40m"],
            "unexpected flash settings")
    table = (image / FILES["0x8000"]).read_bytes()
    for i, expected in enumerate(PARTS):
        magic, kind, subtype, offset, length, name, flags = struct.unpack_from("<HBBII16sI", table, 32*i)
        require(magic == 0x50aa and flags == 0 and
                (kind, subtype, offset, length, name.rstrip(b"\0")) == expected, "partition mismatch")
    require(table[128:144] == b"\xeb\xeb" + b"\xff"*14 and
            table[144:160] == hashlib.md5(table[:128]).digest() and set(table[160:]) == {255}, "table checksum/end")
    app = (image / FILES["0x10000"]).read_bytes()
    elf = hashlib.sha256((image / "arti_runtime_probe.elf").read_bytes()).digest()
    require(len(app) <= PARTS[2][3] and app[0xb0:0xd0] == elf, "app/ELF mismatch")
    require((image / FILES["0x2000"]).stat().st_size <= 0x6000, "oversize bootloader")
    return desc


def capture(path):
    import serial
    from esptool.reset import HardReset
    dev = serial.Serial(port=None, baudrate=115200, timeout=0.25)
    dev.dtr = dev.rts = False
    dev.port = "COM8"
    with path.open("xb", buffering=0) as out, dev:
        dev.reset_input_buffer()
        HardReset(dev)()
        deadline = time.monotonic() + 105
        tail = b""
        while time.monotonic() < deadline:
            chunk = dev.read(min(dev.in_waiting or 1, 16384))
            out.write(chunk)
            tail = (tail + chunk)[-8192:]
            if any(s in tail for s in (b'"event":"result"', b'Guru Meditation', b'abort() was called')):
                deadline = min(deadline, time.monotonic()+2)


def install(mode, image, out):
    desc = layout(image)
    def esp(name, *args):
        path = out / (name + ".log")
        with path.open("xb") as log:
            subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32p4", "-p", "COM8",
                            "-b", "921600", "--after", "no-reset", *args], cwd=image, check=True,
                           stdout=log, stderr=subprocess.STDOUT)
        return path.read_text(errors="replace")
    for cmd in ["chip-id", "flash-id"]:
        result = esp(cmd, cmd)
        require("ESP32-P4 (revision v1.3)" in result, "unexpected board")
        if cmd == "flash-id":
            require("Detected flash size: 32MB" in result, "unexpected flash capacity")
    if mode == "writer":
        blank = out / "blank.bin"
        blank.write_bytes(b"\xff"*0x40000)
        esp("check-unused-range", "verify-flash", "0x810000", str(blank))
        pairs = FILES
    else:
        esp("check-layout", "verify-flash", "0x8000", FILES["0x8000"])
        pairs = {"0x10000": FILES["0x10000"]}
    arguments = [arg for pair in pairs.items() for arg in pair]
    log = esp("write", "write-flash", *desc["write_flash_args"], *arguments)
    require(log.count("Hash of data verified") == len(pairs), "incomplete flash verification")
    capture(out / "serial.raw")


def parse_run(image, raw, experiment):
    require(raw.endswith(b"\n"), "incomplete final UART line")
    require(not any(marker in raw for marker in (b"Guru Meditation", b"panic'ed", b"panicked at",
                                                b"abort() was called", b"Stack canary watchpoint")),
            "target panic")
    require(raw.count(b"ESP-ROM:") == 1 and b"ESP-ROM:esp32p4" in raw and b"rst:0x" in raw,
            "missing or repeated reset")
    require(0 <= raw.find(b"ESP-ROM:esp32p4") < raw.find(b"SG27 {"), "missing initial ROM banner")
    require(all(b"SG27 " not in line or line.count(b"SG27 ") == 1 and b"SG27 {" in line
                for line in raw.splitlines()), "malformed UART record")
    rows = [json.loads(line.split(b"SG27 ",1)[1]) for line in raw.splitlines() if b"SG27 {" in line]
    require(len(rows) >= 2, "missing boot/result records")
    boot, result = rows[0], rows[-1]
    require(sum(r["event"] == "boot" for r in rows) == 1 and
            sum(r["event"] == "result" for r in rows) == 1, "ambiguous boot/result")
    require(boot["event"] == "boot" and boot["experiment"] == experiment and boot["revision"] == 103 and
            boot["board"] == "waveshare-p4-poe" and boot["profile"] == "C" and
            boot["cores"] == 2 and boot["cpu_hz"] == 360000000 and boot["tick_hz"] == 100 and
            boot["flash_bytes"] == boot["psram_bytes"] == 32*1024*1024 and
            boot["elf_sha256"] == hashlib.sha256((image/"arti_runtime_probe.elf").read_bytes()).hexdigest(),
            "boot identity")
    require(result == {"event":"result","status":"PASS","rc":0,"alloc_fail":0}, "firmware failure")
    return rows


def validate_phases(phases, expected_phases):
    require([(r["phase"],r["cycle"]) for r in phases] == expected_phases,
            "phase order")
    for seq, row in enumerate(phases, 1):
        require(row["seq"] == seq and row["core"] == int(row["phase"] == 20), "phase sequence/core")
        require(row["internal_stack"] == 1 and row["stack_free_bytes"] > 0 and
                row["tasks"] > 0 and row["other_fail"] == 0, "stack/tasks/allocator verdict")
        for region in ("internal", "psram"):
            free, low, largest, fail = row[region]
            require(0 <= low <= free and 0 < largest <= free and fail == 0, "heap evidence")
    require(phases[0]["us"] >= 0 and all(a["us"] <= b["us"] for a,b in zip(phases,phases[1:])),
            "non-monotonic phases")
    require(phases[-1]["tasks"] == phases[0]["tasks"], "runtime tasks remain after shutdown")


def replay(mode, image, serial, writer):
    raw = serial.read_bytes()
    rows = parse_run(image, raw, "035")
    boot = rows[0]
    events = {r["event"]:r["value"] for r in rows if "value" in r}
    require(len(events) == sum("value" in r for r in rows), "duplicate measurement")
    is_writer = mode == "writer"
    expected = {"provision_mode": int(is_writer), "storage_healthy": 1, "provider_denials": 2,
                "aligned_zeroed_realloc_placement": 1,
                "sqlite_nomem": 0, "sqlite_external_arena": 1572864, "nvs_set_calls": 19 if is_writer else 0,
                "external_set_buffers": 16 if is_writer else 0}
    require(all(events.get(k) == v for k,v in expected.items()), "state/placement verdict")
    require(40000 <= events.get("timer_us", -1) <= 2000000, "timer progress")
    phases = [r for r in rows if r["event"] == "phase"]
    expected_phases = [(1,0),(20,0),(2,0),(30,0),(34,0),(31,0)]
    expected_phases += ([(33,7),(33,19)] if is_writer else []) + [(32,0),(6,0)]
    validate_phases(phases, expected_phases)
    if not is_writer:
        prior = json.loads(writer.read_text())
        require(prior["mode"] == "writer" and prior["status"] == "PASS" and
                prior["fingerprint"] == events["restart_fingerprint"], "writer/reader fingerprint")
    return rows, {"mode":mode, "status":"PASS","elf_sha256":boot["elf_sha256"],
                  "fingerprint":events["restart_fingerprint"],"serial_sha256":hashlib.sha256(raw).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["writer","reader"])
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replay", type=Path, help="saved ROM-to-verdict stream; no serial device is opened")
    parser.add_argument("--writer-verdict", type=Path)
    args = parser.parse_args()
    if args.mode == "reader" and args.writer_verdict is None:
        parser.error("reader requires --writer-verdict")
    image, out = args.image.resolve(), args.output.resolve()
    layout(image)
    out.mkdir(parents=True, exist_ok=False)
    if not args.replay:
        install(args.mode,image,out)
    rows, verdict = replay(args.mode,image,args.replay or out/"serial.raw",args.writer_verdict)
    (out/"records.jsonl").write_text("".join(json.dumps(r,separators=(",",":"))+"\n" for r in rows),newline="\n")
    (out/"verdict.json").write_text(json.dumps(verdict,indent=2)+"\n",newline="\n")
    print(json.dumps(verdict))

if __name__ == "__main__":
    main()
