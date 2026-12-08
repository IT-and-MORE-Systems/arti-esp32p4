"""#080 COM8 runner for the live Tor client (LAB ONLY).

Steps, each through the reviewed board procedure (board.py) of #052:

  stage LABEL BUILD          copy a built image into PRIVATE/matched/LABEL
  run LABEL MODE RUN         install LABEL if needed, provision, capture UART
  finish                     reinstall #049, verify all Guard bytes, recovery boot

MODE is single (bootstrap, exit stream, onion stream) or soak (30 minutes).
The private campaign directory holds the attempt ledger (at most 20 board
bootstrap attempts), the raw UART captures and the installed-image record.
Credentials are read from the configured private file and only written to
COM8 inside the CRC-checked 173-byte record; the device never echoes them.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import zlib

HERE = Path(__file__).resolve().parent
NETWORK = HERE.parent / "arti-p4-network"
sys.path.insert(0, str(NETWORK))
sys.path.insert(0, str(HERE.parent / "arti-p4-state"))
from hardware import FILES, layout, require  # noqa: E402

LIMIT = 20
MODES = {"single": (0, 15 * 60), "soak": (1, 50 * 60)}
COPY = list(FILES.values()) + ["flasher_args.json", "arti_runtime_probe.elf", "arti_runtime_probe.map", "config/sdkconfig.json"]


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
    cmd = [sys.executable, "-B", str(NETWORK / "board.py"), step, str(root),
           "--identity-log", cfg["identity_log"], "--guard-reference", cfg["guard_reference"],
           "--recovery", cfg["recovery"], *map(str, options)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    (root / "board.log").open("a").write(f"{time.time():.0f} {step} rc={r.returncode} {r.stdout.strip()[-200:]}\n")
    require(r.returncode == 0, f"COM8 {step} did not verify")


def installed(root):
    p = root / "installed.json"
    return read(p)["matched"] if p.exists() else None


def set_installed(root, matched):
    save(root / "installed.json", {"matched": None if matched is None else str(matched)})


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


def run(root, label, mode_name, run_label):
    import serial
    from esptool.reset import HardReset
    cfg = config(root)
    matched = root / "matched" / label
    ids = read(matched / "identity.json")
    folder = root / "runs" / run_label
    folder.mkdir(parents=True)
    current = installed(root)
    if current != str(matched):
        if not (root / "guard-before.bin").exists():
            board(root, cfg, "backup")
        opts = ["--candidate", matched] + (["--current", current] if current else [])
        board(root, cfg, "install", *opts)
        set_installed(root, matched)
    mode, seconds = MODES[mode_name]
    port = serial.Serial(port=None, baudrate=115200, timeout=0.25)
    port.dtr = port.rts = False
    port.port = "COM8"
    receipt = {"label": run_label, "image": label, "mode": mode_name, "elf_sha256": ids["elf_sha256"]}
    booted = sent = False
    with (folder / "device.uart").open("xb") as out, port:
        port.reset_input_buffer()
        HardReset(port)()
        start = time.monotonic()
        deadline = start + seconds
        buf = bytearray()
        while time.monotonic() < deadline:
            chunk = port.read(port.in_waiting or 1)
            if not chunk:
                continue
            out.write(chunk)
            buf.extend(chunk)
            while b"\n" in buf:
                line, _, rest = bytes(buf).partition(b"\n")
                buf[:] = rest
                line = line.strip()
                if line.startswith(b"SG27 ") and b'"event":"boot"' in line:
                    row = json.loads(line[5:])
                    require(not booted and row["elf_sha256"] == ids["elf_sha256"], "unexpected boot identity")
                    booted = True
                if line == b"SG52 INPUT":
                    require(booted and not sent, "invalid provisioning phase")
                    receipt["attempt"] = reserve(root, run_label)
                    data = frame(cfg["credentials"], mode)
                    try:
                        require(port.write(data) == len(data), "short provisioning write")
                    finally:
                        data[:] = bytes(len(data))
                    sent = True
                    receipt["sent_s"] = round(time.monotonic() - start, 3)
                if line.startswith(b"SG27 ") and b'"event":"result"' in line:
                    receipt["result"] = json.loads(line[5:])
                    deadline = min(deadline, time.monotonic() + 2)
                if b"Guru Meditation" in line or b"abort() was called" in line:
                    receipt["panic"] = True
                    deadline = min(deadline, time.monotonic() + 8)
        receipt["seconds"] = round(time.monotonic() - start, 3)
    receipt["uart_sha256"] = sha((folder / "device.uart").read_bytes())
    save(folder / "receipt.json", receipt)
    print(json.dumps({k: receipt.get(k) for k in ("label", "attempt", "result", "panic", "seconds")}))


def finish(root):
    cfg = config(root)
    current = installed(root)
    if current:
        board(root, cfg, "recover", "--current", current)
    set_installed(root, None)
    board(root, cfg, "verify")
    sys.path.insert(0, str(NETWORK))
    import local_campaign
    result = local_campaign.recovery_boot()
    save(root / "recovery.json", result)
    print(json.dumps(result))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root", type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage"); s.add_argument("label"); s.add_argument("build")
    s = sub.add_parser("run"); s.add_argument("label"); s.add_argument("mode", choices=sorted(MODES)); s.add_argument("run_label")
    sub.add_parser("finish")
    a = p.parse_args()
    if a.cmd == "stage":
        stage(a.root, a.label, a.build)
    elif a.cmd == "run":
        run(a.root, a.label, a.mode, a.run_label)
    else:
        finish(a.root)


if __name__ == "__main__":
    main()
