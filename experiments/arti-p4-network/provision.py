"""Freeze a private target list, then provision one bounded COM8 diagnostic."""
import argparse
import base64
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import sqlite3
import struct
import subprocess
import time
import zlib

REV = "1feb307b60d84e6e87d5477728d2465b785e2f42"
FALLBACKS = "crates/tor-dircommon/data/fallback_dirs.rs"
CASES = {"positive": 0, "identity": 1, "cold": 2, "fault": 3, "channel-loss": 4, "pending-loss": 5}
# Only complete, validated schemas are retained. The UART transmit direction is never captured.
EVENTS = set("retirement_timeout rx_peak_bytes tx_peak_bytes resource_phase dma_free dma_largest dma_min loss_result loss_bits loss_call_to_return_us loss_event_to_return_us station_loss_observed station_reconnected channel_loss_requested pending_loss_requested link_progress tls_certificate certs_verified heartbeat_max_us tls_rng_calls resolver_rejected entropy_init_us entropy_ready cp_boot_version cp_chip cp_rpc_tag cp_transfer_size cp_version_rc cp_major cp_minor cp_patch cp_caps cp_ext_caps ram_storage_rc ram_storage_ack station_ip_us tcp_us tls_us tls_version cipher group link_version identity_rejected cold_denied post_kx_fault_armed CHANNEL_AUTHENTICATED retire_us owned_workers storage_calls".split())


def records(lab):
    src = subprocess.check_output(["git", "show", f"{REV}:{FALLBACKS}"], cwd=lab)
    blocks = re.findall(rb'fallback\(\s*"([0-9A-Fa-f]{40})",\s*"([A-Za-z0-9+/]+)",\s*&\[(.*?)\]', src, re.S)
    targets = []
    for rsa, ed, ports in blocks:
        addrs = [v for v in re.findall(rb'"([^"]+)"', ports) if b"[" not in v]
        if addrs:
            ip, port = addrs[0].decode("ascii").split(":")
            entry = ipaddress.IPv4Address(ip).packed + struct.pack(">H", int(port)) + base64.b64decode(ed + b"=") + bytes.fromhex(rsa.decode())
            if len(entry) != 58:
                raise ValueError("invalid pinned tuple")
            targets.append(entry)
    return hashlib.sha256(src).hexdigest(), targets


def freeze(args):
    digest, targets = records(args.lab)
    indices = args.indices
    if not 1 <= len(set(indices)) == len(indices) <= 3 or min(indices) < 0:
        raise ValueError("choose one to three distinct entries")
    with args.manifest.open("x", encoding="utf-8") as out:
        json.dump({"source": digest, "revision": REV, "indices": indices,
                   "records": [targets[i].hex() for i in indices]}, out)


def payload(args):
    digest, targets = records(args.lab)
    manifest = json.loads(args.manifest.read_text())
    indices = manifest["indices"]
    if not 1 <= len(set(indices)) == len(indices) <= 3 or min(indices) < 0 or manifest["revision"] != REV or manifest["source"] != digest or manifest["records"] != [targets[i].hex() for i in indices]:
        raise ValueError("private target provenance")
    record = targets[indices[args.target]]
    return uart_frame(args.credentials, record, CASES[args.case])


def uart_frame(credentials, record, mode):
    cfg = json.loads(credentials.read_bytes())
    ssid, password = cfg["ssid"].encode(), cfg["password"].encode()
    if not 1 <= len(ssid) <= 32 or len(password) > 64 or b"\0" in ssid + password:
        raise ValueError("private input length")
    frame = bytearray(struct.pack("<4sBB32s64s58sqB", b"SG52", len(ssid), len(password),
                                 ssid, password, record, time.time_ns() // 1000000, mode))
    frame.extend(struct.pack("<I", zlib.crc32(frame)))
    return frame


def reserve(args):
    db = sqlite3.connect(args.manifest.with_suffix(".sqlite"))
    try:
        db.execute("CREATE TABLE IF NOT EXISTS attempts(t REAL, manifest TEXT, target INTEGER)")
        db.execute("BEGIN IMMEDIATE")
        count, last = db.execute("SELECT COUNT(*), MAX(t) FROM attempts").fetchone()
        digest = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
        if db.execute("SELECT COUNT(*) FROM attempts WHERE manifest != ?", (digest,)).fetchone()[0]:
            raise ValueError("changed target list")
        needed = 2 if args.case.endswith("-loss") else 1
        db.execute("CREATE TABLE IF NOT EXISTS unused(reservation INTEGER PRIMARY KEY, evidence TEXT UNIQUE)")
        unused = db.execute("SELECT COUNT(*) FROM unused").fetchone()[0]
        if count - unused + needed > 12 or last is not None and time.time() - last < 15:
            raise ValueError("attempt budget or backoff")
        db.executemany("INSERT INTO attempts VALUES(?,?,?)", [(time.time(), digest, args.target)] * needed)
        db.commit()
    finally:
        db.close()


def reconcile(args):
    # A two-leg loss case reserves both connections up front. Reconcile only the
    # unused second leg of a completed run whose device exited before reconnect.
    capture = args.capture.read_bytes()
    rows = [json.loads(v.removeprefix(b"SG27 ")) for v in capture.splitlines()
            if v.startswith((b"{", b"SG27 {"))]
    elf = hashlib.sha256(args.elf.read_bytes()).hexdigest()
    if rows[0].get("boot_elf") != elf or sum("boot_elf" in r for r in rows) != 1:
        raise ValueError("unmatched loss run")
    events = [r.get("event") for r in rows]
    if (rows[-1].get("status") != "FAIL" or rows[-1].get("rc") not in (33,57) or
            "station_loss_observed" in events or "station_reconnected" in events or
            events.count("tcp_us") != 1 or events.count("owned_workers") != 1):
        raise ValueError("cannot prove unused second leg")
    db = sqlite3.connect(args.manifest.with_suffix(".sqlite"))
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS unused(reservation INTEGER PRIMARY KEY, evidence TEXT UNIQUE)")
        pair = list(db.execute("SELECT rowid,t,manifest,target FROM attempts WHERE rowid IN (?,?) ORDER BY rowid",
                               (args.second - 1,args.second)))
        stat = args.capture.stat()
        if (len(pair) != 2 or pair[0][1:] != pair[1][1:] or
                pair[1][2] != hashlib.sha256(args.manifest.read_bytes()).hexdigest() or
                not stat.st_ctime <= pair[1][1] <= stat.st_mtime):
            raise ValueError("not a matching two-leg reservation")
        db.execute("INSERT INTO unused VALUES(?,?)",(args.second,hashlib.sha256(capture).hexdigest()))
        db.commit()
    finally:
        db.close()

def safe_line(line):
    if re.fullmatch(rb"SG52 STACK (1|2|6) [a-f0-9]{8} [0-9]{1,7}", line):
        return line.decode()
    if line in (b"SG52 INPUT", b"SG48 ENTROPY_FATAL", b"SG48 FATAL_BOOT_HELD"):
        return line.decode()
    if not line.startswith(b"SG27 "):
        return None
    try:
        data = json.loads(line[5:])
    except (ValueError, UnicodeError):
        return None
    event = data.get("event") if isinstance(data, dict) else None
    if event in EVENTS and set(data) == {"event","value"} and type(data["value"]) is int:
        return "SG27 " + json.dumps({"event": event, "value": data["value"]}, separators=(",",":"))
    if event == "boot" and data.get("experiment") == "052" and re.fullmatch("[a-f0-9]{64}", str(data.get("elf_sha256"))):
        return json.dumps({"boot_elf": data["elf_sha256"], **{k: data[k] for k in ("revision","flash_bytes","psram_bytes","cpu_hz") if type(data.get(k)) is int}})
    if event == "result" and data.get("status") in ("FAIL","PASS") and all(type(data.get(k)) is int for k in ("rc","alloc_fail")):
        return json.dumps({k:data[k] for k in ("event","status","rc","alloc_fail")})
    if event == "phase" and all(type(data.get(k)) is int for k in ("seq","phase","cycle","us","core","stack_free_bytes","internal_stack","tasks","other_fail")) and all(isinstance(data.get(k),list) and len(data[k]) == 4 and all(type(n) is int for n in data[k]) for k in ("psram","internal")):
        return json.dumps({k:data[k] for k in ("event","seq","phase","cycle","us","core","stack_free_bytes","internal_stack","tasks","other_fail","psram","internal")})
    return None


def run(args, *, frame_builder=payload, before_write=None, deadline_seconds=120,
        receive_filter=safe_line):
    import serial
    from esptool.reset import HardReset
    elf = hashlib.sha256(args.elf.read_bytes()).hexdigest()
    port = serial.Serial(port=None, baudrate=115200, timeout=0.25)
    port.dtr = port.rts = False
    port.port = "COM8"
    armed = ram = remote_ack = sent = fatal = False
    with args.output.open("x", encoding="ascii") as out, port:
        port.reset_input_buffer()
        HardReset(port)()
        deadline = time.monotonic() + deadline_seconds
        linebuf = bytearray()
        while time.monotonic() < deadline:
            chunk = port.read_until(b"\n", 1024)
            linebuf.extend(chunk)
            if len(linebuf) > 2048:
                raise ValueError("oversized UART line")
            if not linebuf.endswith(b"\n"):
                continue
            line = receive_filter(bytes(linebuf).strip())
            linebuf.clear()
            if line is None:
                continue
            print(line, file=out, flush=True)
            if line == "SG48 ENTROPY_FATAL":
                fatal = True
            if line == "SG48 FATAL_BOOT_HELD" and args.case == "fault" and armed and sent and fatal:
                print("device result expected entropy stop")
                return 0
            if line.startswith('{"boot_elf"'):
                if armed or json.loads(line)["boot_elf"] != elf:
                    raise ValueError("unexpected boot identity")
                armed = True
            if line.startswith("SG27 ") and json.loads(line[5:]) == {"event":"ram_storage_rc","value":0}:
                remote_ack = True
            if line.startswith("SG27 ") and json.loads(line[5:]) == {"event":"ram_storage_ack","value":1}:
                ram = True
            if line == "SG52 INPUT":
                if not armed or not remote_ack or not ram or sent:
                    raise ValueError("invalid provisioning phase")
                data = frame_builder(args)
                try:
                    if before_write is not None:
                        before_write(args)
                    elif args.case != "cold":
                        reserve(args)
                    sent = True
                    if port.write(data) != len(data):
                        raise ValueError("short private provisioning write")
                finally:
                    data[:] = bytes(len(data))
            if line.startswith('{"event": "result"'):
                data = json.loads(line)
                print("device result", data["status"], "category", data["rc"])
                return 0 if data["status"] == "PASS" and armed and sent else 1
        print("device deadline")
        return 1


def check_public(args):
    """Scan staged blobs and ZIP members without printing any private needle."""
    import io
    import zipfile
    cfg = json.loads(args.credentials.read_bytes())
    needles = [v.encode() for v in (cfg["ssid"], cfg["password"]) if v]
    for item in json.loads(args.manifest.read_bytes())["records"]:
        record = bytes.fromhex(item)
        ip = str(ipaddress.IPv4Address(record[:4])).encode()
        needles.extend((ip, record, record[6:38], record[38:], record[38:].hex().encode(),
                        base64.b64encode(record[6:38]).rstrip(b"=")))
    def scan(data):
        if any(v in data for v in needles):
            raise ValueError("private value in publication input")
        if data.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for name in archive.namelist():
                    scan(name.encode())
                    scan(archive.read(name))
    files = subprocess.check_output(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z", args.base])
    names = [name.decode() for name in files.split(b"\0") if name]
    if not names:
        raise ValueError("empty publication set")
    for name in names:
        scan(subprocess.check_output(["git", "show", ":" + name]))
    print("PASS private-value scan of", len(names), "Git blobs including archive members")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("manifest", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    s = sub.add_parser("freeze")
    s.add_argument("indices", type=int, nargs="+")
    s = sub.add_parser("reconcile")
    s.add_argument("second", type=int)
    s.add_argument("elf", type=Path)
    s.add_argument("capture", type=Path)
    s = sub.add_parser("run")
    s.add_argument("credentials", type=Path)
    s.add_argument("elf", type=Path)
    s.add_argument("output", type=Path)
    s.add_argument("--target", type=int, choices=range(3), default=0)
    s.add_argument("--case", choices=CASES, default="positive")
    s = sub.add_parser("check-public")
    s.add_argument("credentials", type=Path)
    s.add_argument("base")
    args = parser.parse_args()
    if args.action == "check-public":
        check_public(args)
        return 0
    if args.action == "freeze":
        freeze(args)
        return 0
    if args.action == "reconcile":
        reconcile(args)
        return 0
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
