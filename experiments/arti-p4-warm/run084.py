"""#084 COM8 runner (LAB ONLY): durable Guard state, directory slots, warm start.

  stage LABEL BUILD                copy a built image into PRIVATE/matched/LABEL
  install LABEL                    backup once, then write table and app (board082.py)
  erase                            erase tor_state and tor_dir (explicit cold start)
  run LABEL MODE RUN [--seed N]    hard reset, provision, capture UART

MODE: cold (provision an empty Guard state), warm, onion20, soak (4 h),
soak-cold (the 4 h run starting with provisioning), full (a forced full
consensus download on the running client, E2),
reset-state (hard reset during a state write), reset-dir (hard reset during a
directory snapshot write).

#084 changes against run082.py: at most 30 board bootstraps; every boot's
esp_reset_reason is recorded (a second boot inside one run is an unexplained
restart unless the runner itself reset the board); when the serial port is lost
the runner reopens it by itself, keeps appending to the same capture and never
moves DTR or RTS (the port is opened with both low, as at the start).

The private campaign directory holds the attempt ledger, raw UART captures and
credentials; none of it is published. Credentials go to COM8 only inside the
CRC-checked 173-byte record; the device never echoes them.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import time
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from board082 import FILES, layout  # noqa: E402

LIMIT = 30
MODES = {"cold": (0x80, 20 * 60), "warm": (0, 15 * 60), "onion20": (2, 35 * 60),
         "soak": (3, 260 * 60), "soak-cold": (0x83, 260 * 60), "reset-state": (4, 15 * 60),
         "reset-dir": (5, 15 * 60), "full": (6, 35 * 60)}
COPY = list(FILES.values()) + ["flasher_args.json", "arti_runtime_probe.elf", "arti_runtime_probe.map",
                               "config/sdkconfig.json"]


def require(condition, message):
    if not condition:
        raise SystemExit(f"FAIL {message}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(p):
    return json.loads(Path(p).read_text())


def save(p, data):
    Path(p).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")


def config(root):
    cfg = read(root / "app.json")
    require(sha(Path(cfg["credentials"]).read_bytes()) == cfg["credentials_sha256"], "credential file changed")
    return cfg


def board(root, cfg, step, *options):
    cmd = [sys.executable, "-B", str(HERE / "board082.py"), step, str(root),
           "--identity-log", cfg["identity_log"], "--guard-reference", cfg["guard_reference"], *map(str, options)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    with (root / "board.log").open("a") as log:
        log.write(f"{time.time():.0f} {step} rc={r.returncode} {(r.stdout + r.stderr).strip()[-300:]}\n")
    require(r.returncode == 0, f"COM8 {step} did not verify")


def stage(root, label, build):
    build, dest = Path(build), root / "matched" / label
    dest.mkdir(parents=True)
    for rel in COPY:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(build / rel, dest / rel)
    layout(dest)
    ids = {"app_sha256": sha((dest / FILES["0x10000"]).read_bytes()),
           "elf_sha256": sha((dest / "arti_runtime_probe.elf").read_bytes()),
           "app_bytes": (dest / FILES["0x10000"]).stat().st_size}
    save(dest / "identity.json", ids)
    print(json.dumps(ids))


def install(root, label):
    cfg = config(root)
    if not (root / "protected-before.bin").exists():
        board(root, cfg, "backup")
    board(root, cfg, "install", "--candidate", root / "matched" / label)
    save(root / "installed.json", {"matched": label})


def erase(root):
    board(root, config(root), "erase", "--state", "--dir")


def ledger(root):
    p = root / "attempts.json"
    return read(p) if p.exists() else {"board": []}


def reserve(root, label):
    data = ledger(root)
    require(len(data["board"]) < LIMIT, "board bootstrap budget exhausted")
    if data["board"]:
        require(time.time() - data["board"][-1]["t"] >= 60, "backoff between board attempts")
    data["board"].append({"t": time.time(), "label": label})
    save(root / "attempts.json", data)
    return len(data["board"])


def frame(credentials, mode):
    cfg = json.loads(Path(credentials).read_bytes())
    ssid, password = cfg["ssid"].encode(), cfg["password"].encode()
    require(1 <= len(ssid) <= 32 and len(password) <= 64 and b"\0" not in ssid + password, "private input length")
    data = bytearray(struct.pack("<4sBB32s64s58sqB", b"SG52", len(ssid), len(password), ssid, password,
                                 bytes(58), time.time_ns() // 1000000, mode))
    data.extend(struct.pack("<I", zlib.crc32(data)))
    return data


def run(root, label, mode_name, run_label, seed):
    import serial
    from esptool.reset import HardReset
    cfg = config(root)
    require(read(root / "installed.json")["matched"] == label, "image not installed")
    ids = read(root / "matched" / label / "identity.json")
    folder = root / "runs" / run_label
    folder.mkdir(parents=True)
    mode, seconds = MODES[mode_name]
    rng = random.Random(seed)
    # reset-dir: reset during the Nth chunk write of the first forced snapshot.
    target_chunk = rng.randint(2, 12)
    def open_port():
        # Both control lines low before the port opens, so that neither the first
        # open nor a reconnect moves DTR or RTS (they drive EN and IO0 on this board).
        p = serial.Serial(port=None, baudrate=115200, timeout=0.05)
        p.dtr = p.rts = False
        p.port = "COM8"
        return p

    port = open_port()
    receipt = {"label": run_label, "image": label, "mode": mode_name, "elf_sha256": ids["elf_sha256"],
               "boots": [], "reconnects": []}
    booted = sent = armed = False
    chunks = 0
    open_job = None
    with (folder / "device.uart").open("xb") as out, port:
        port.reset_input_buffer()
        HardReset(port)()
        start = time.monotonic()
        deadline = start + seconds
        buf = bytearray()
        while time.monotonic() < deadline:
            try:
                chunk = port.read(port.in_waiting or 1)
            except (serial.SerialException, OSError):
                # The host lost the port (USB disconnect or board power loss, #082 F4b).
                # Keep the capture, reopen the port by itself (no DTR or RTS change)
                # and carry on recording; give up after ten minutes.
                lost = time.monotonic()
                receipt["reconnects"].append({"lost_s": round(lost - start, 3)})
                try:
                    port.close()
                except (serial.SerialException, OSError):
                    pass
                back = False
                while time.monotonic() < lost + 600 and time.monotonic() < deadline:
                    time.sleep(1)
                    try:
                        port = open_port()
                        port.open()
                        back = True
                        break
                    except (serial.SerialException, OSError):
                        continue
                if not back:
                    receipt["host_error"] = "serial port lost"
                    break
                receipt["reconnects"][-1]["back_s"] = round(time.monotonic() - start, 3)
                continue
            if not chunk:
                continue
            out.write(chunk)
            buf.extend(chunk)
            while b"\n" in buf:
                line, _, rest = bytes(buf).partition(b"\n")
                buf[:] = rest
                line = line.strip()
                if line.startswith(b"SG27 ") and b'"event":"reset_reason"' in line:
                    # esp_reset_reason(), printed at every boot before provisioning.
                    receipt["boots"].append({"s": round(time.monotonic() - start, 3),
                                             "reset_reason": json.loads(line[5:])["code"]})
                if line.startswith(b"SG27 ") and b'"event":"boot"' in line and sent and "reset" not in receipt \
                        and mode_name not in ("reset-state", "reset-dir"):
                    # A second boot that the runner did not cause: record it and stop here.
                    receipt["unexplained_restart"] = {"s": round(time.monotonic() - start, 3)}
                    deadline = min(deadline, time.monotonic() + 3)
                if line.startswith(b"SG27 ") and b'"event":"boot"' in line and not sent:
                    row = json.loads(line[5:])
                    require(not booted and row["elf_sha256"] == ids["elf_sha256"], "unexpected boot identity")
                    booted = True
                if line == b"SG52 INPUT" and not sent:
                    require(booted, "invalid provisioning phase")
                    receipt["attempt"] = reserve(root, run_label)
                    data = frame(cfg["credentials"], mode)
                    try:
                        require(port.write(data) == len(data), "short provisioning write")
                    finally:
                        data[:] = bytes(len(data))
                    sent = True
                    receipt["sent_s"] = round(time.monotonic() - start, 3)
                if line.startswith(b"SG82 ") and b'"event":"rewrite_ready"' in line:
                    armed = True
                if line.startswith(b"SG82 FLASH "):
                    job = json.loads(line[11:])
                    if job["op"] == "begin":
                        open_job = job
                    elif job["op"] == "end":
                        open_job = None
                    if armed and job["op"] == "begin":
                        hit = (mode_name == "reset-state" and job["kind"] == "state") or \
                              (mode_name == "reset-dir" and job["kind"] == "dir_write" and (chunks := chunks + 1) >= target_chunk)
                        if hit:
                            HardReset(port)()
                            receipt["reset"] = {"kind": job["kind"], "chunk": chunks if mode_name == "reset-dir" else None,
                                                "s": round(time.monotonic() - start, 3)}
                            deadline = min(deadline, time.monotonic() + 4)
                            armed = False
                if line.startswith(b"SG27 ") and b'"event":"result"' in line:
                    receipt["result"] = json.loads(line[5:])
                    deadline = min(deadline, time.monotonic() + 2)
                if b"Guru Meditation" in line or b"abort() was called" in line:
                    receipt["panic"] = True
                    deadline = min(deadline, time.monotonic() + 8)
        port.close()
        receipt["seconds"] = round(time.monotonic() - start, 3)
    if "reset" in receipt:
        # A job that ended before the reset line was read would show an "end".
        receipt["reset"]["job_open_at_reset"] = open_job is not None
    receipt["uart_sha256"] = sha((folder / "device.uart").read_bytes())
    save(folder / "receipt.json", receipt)
    print(json.dumps({k: receipt.get(k) for k in ("label", "attempt", "result", "reset", "panic", "seconds",
                                                  "boots", "reconnects", "unexplained_restart", "host_error")}))
    # A panic or a missing result stops a scripted series (non-zero exit).
    require(not receipt.get("panic") and not receipt.get("unexplained_restart")
            and (receipt.get("result") or {}).get("status") == "PASS" or "reset" in receipt,
            f"run {run_label} did not pass")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root", type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage"); s.add_argument("label"); s.add_argument("build")
    s = sub.add_parser("install"); s.add_argument("label")
    sub.add_parser("erase")
    s = sub.add_parser("run"); s.add_argument("label"); s.add_argument("mode", choices=sorted(MODES))
    s.add_argument("run_label"); s.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    if a.cmd == "stage":
        stage(a.root, a.label, a.build)
    elif a.cmd == "install":
        install(a.root, a.label)
    elif a.cmd == "erase":
        erase(a.root)
    else:
        run(a.root, a.label, a.mode, a.run_label, a.seed)


if __name__ == "__main__":
    main()
