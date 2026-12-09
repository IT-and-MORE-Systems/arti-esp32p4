"""#088 COM8 runner (LAB ONLY): Tor over the board's Ethernet.

  backup                      once: private copies of nvs_keep, phy_init, the core's NVS
                              and the #086 Guard state (board088.py backup)
  stage LABEL BUILD           copy a built image into PRIVATE/matched/LABEL; record that the
                              ELF has no Wi-Fi driver (esp_wifi, esp_hosted)
  install LABEL               write table and app (board088.py; protected regions checked)
  erase [--state] [--dir]     for a cold start
  run LABEL RUN MODE [--cold] [--pull-after-min M] [--minutes N]
                              hard reset, send the UTC record, capture the UART

Modes (board.rs): 0 single (exit and onion stream, snapshot), 7 a stream every minute
for 12 minutes, 8 the 4-hour soak (a stream every 5 minutes). --cold provisions a new
Guard state (tor_state and tor_dir erased before). --pull-after-min asks Sascha, in
German, to pull the network cable M minutes after Tor is ready; the runner waits for the
board's link-down event, counts 30 s, asks for the cable back and waits for the address.
At most two cable pulls in all (PRIVATE/pulls.json).

Limits: at most 30 board bootstraps, at least 60 s apart (PRIVATE/attempts.json). The
private folder keeps the raw UART capture; the receipt (PRIVATE/runs/RUN/receipt.json)
holds numbers, fixed names and hashes only and is the input of summarize088.py.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from board088 import ELF, FILES, layout  # noqa: E402

LIMIT = 30
PULLS = 2
COPY = list(FILES.values()) + ["flasher_args.json", ELF, "tor_eth_device.map", "config/sdkconfig.json"]
NM = "D:/SimpleGo/espressif/tools/riscv32-esp-elf/esp-15.2.0_20251204/riscv32-esp-elf/bin/riscv32-esp-elf-nm.exe"
WIFI_SYMBOLS = re.compile(r"\b(esp_wifi_init|esp_wifi_start|esp_wifi_connect|eh_host_init|esp_hosted_init|wifi_init_config)\b")


def require(condition, message):
    if not condition:
        raise SystemExit(f"FAIL {message}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(p):
    return json.loads(Path(p).read_text())


def save(p, data):
    Path(p).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")


def board(root, step, *options):
    cfg = read(root / "app.json")
    cmd = [sys.executable, "-B", str(HERE / "board088.py"), step, str(root), "--identity-log", cfg["identity_log"],
           *map(str, options)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
    with (root / "board.log").open("a") as log:
        log.write(f"{time.time():.0f} {step} rc={r.returncode} {(r.stdout + r.stderr).strip()[-300:]}\n")
    print((r.stdout + r.stderr).strip()[-300:])
    require(r.returncode == 0, f"COM8 {step} did not verify")


def stage(root, label, build):
    build, dest = Path(build), root / "matched" / label
    dest.mkdir(parents=True)
    for rel in COPY:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(build / rel, dest / rel)
    layout(dest)
    nm = subprocess.run([NM, "--defined-only", str(dest / ELF)], capture_output=True, text=True).stdout
    wifi = sorted(set(WIFI_SYMBOLS.findall(nm)))
    ids = {"app_sha256": sha((dest / FILES["0x10000"]).read_bytes()), "elf_sha256": sha((dest / ELF).read_bytes()),
           "app_bytes": (dest / FILES["0x10000"]).stat().st_size, "wifi_symbols_defined": wifi,
           "ethernet_symbols": sorted(set(re.findall(r"\b(esp_eth_driver_install|esp_eth_phy_new_generic|esp_eth_mac_new_esp32)\b", nm)))}
    save(dest / "identity.json", ids)
    print(json.dumps(ids))


def reserve(root, label):
    p = root / "attempts.json"
    data = read(p) if p.exists() else {"board": []}
    require(len(data["board"]) < LIMIT, "board bootstrap budget exhausted")
    if data["board"]:
        require(time.time() - data["board"][-1]["t"] >= 60, "backoff between board attempts")
    data["board"].append({"t": time.time(), "label": label})
    save(p, data)
    return len(data["board"])


def record(mode):
    data = bytearray(struct.pack("<4sqB", b"SG88", time.time_ns() // 1000000, mode))
    data.extend(struct.pack("<I", zlib.crc32(data)))
    return bytes(data)


def ask(text):
    """Ask Sascha in German: console, a Windows message window, a beep."""
    print("\n" + "=" * 70 + f"\nSASCHA: {text}\n" + "=" * 70, flush=True)
    script = ("Add-Type -AssemblyName PresentationFramework; [console]::beep(880,400); [console]::beep(660,400); "
              f"[System.Windows.MessageBox]::Show('{text}', '#088 Kabeltest COM8') | Out-Null")
    subprocess.Popen(["powershell", "-NoProfile", "-Command", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Device:
    """COM8: lines in a reader thread, JSON rows parsed, raw capture kept privately."""

    def __init__(self, folder, ids):
        import serial
        self.serial = serial
        self.ids = ids
        self.out = (folder / "device.uart").open("xb", buffering=0)
        self.rows, self.dirreq = [], []
        self.lock = threading.Lock()
        self.start = time.monotonic()
        self.boots, self.panic, self.unexplained = [], False, None
        self.sent = False
        self.port = serial.Serial(port=None, baudrate=115200, timeout=0.05)
        self.port.dtr = self.port.rts = False
        self.port.port = "COM8"
        self.port.open()
        self.stop = False
        self.on_input = None

    def now(self):
        return time.monotonic() - self.start

    def reset(self):
        from esptool.reset import HardReset
        self.port.reset_input_buffer()
        HardReset(self.port)()

    def reader(self):
        buf = bytearray()
        while not self.stop:
            try:
                chunk = self.port.read(self.port.in_waiting or 1)
            except (self.serial.SerialException, OSError):
                # #084: reopen without moving DTR or RTS.
                time.sleep(1)
                try:
                    self.port.close()
                    self.port.open()
                except (self.serial.SerialException, OSError):
                    pass
                continue
            if not chunk:
                continue
            self.out.write(chunk)
            buf.extend(chunk)
            while b"\n" in buf:
                raw, _, rest = bytes(buf).partition(b"\n")
                buf[:] = rest
                self.line(raw.strip().decode("utf-8", "replace"))

    def line(self, line):
        t = self.now()
        if line.startswith("SG27 ") and '"event":"reset_reason"' in line:
            self.boots.append({"s": round(t, 3), "reset_reason": json.loads(line[5:])["code"]})
        if line.startswith("SG27 ") and '"event":"boot"' in line:
            row = json.loads(line[5:])
            if self.sent:
                self.unexplained = {"s": round(t, 3)}
            self.boot_ok = row["elf_sha256"] == self.ids["elf_sha256"]
        if line == "SG88 INPUT" and self.on_input:
            self.on_input()
        if "Guru Meditation" in line or "abort() was called" in line or "panicked at" in line:
            self.panic = True
        m = re.search(r"lab088: dirreq path=(\S+) accept_encoding_hex=([0-9a-f]*) headers=(\[.*\])", line)
        if m:
            with self.lock:
                self.dirreq.append({"s": round(t, 3), "path": m[1], "accept_encoding_hex": m[2], "headers": m[3]})
            return
        for prefix in ("SG88 ", "SG82 ", "SG27 "):
            if line.startswith(prefix + "{"):
                try:
                    row = json.loads(line[5:])
                except ValueError:
                    return
                row["_t"] = round(t, 3)
                row["_p"] = prefix[:4]
                with self.lock:
                    self.rows.append(row)
                return

    def find(self, pred, since=0.0):
        with self.lock:
            return [r for r in self.rows if r["_t"] >= since and pred(r)]

    def wait(self, pred, timeout, since=0.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.panic or self.unexplained:
                return None
            hit = self.find(pred, since)
            if hit:
                return hit[0]
            time.sleep(0.2)
        return None


def ev(name):
    return lambda r: r.get("event") == name


def pull(root, dev, rec):
    """One cable pull of 30 s, asked of Sascha in German."""
    p = root / "pulls.json"
    pulls = read(p) if p.exists() else []
    if len(pulls) >= PULLS:
        rec["pull"] = {"skipped": "at most two cable pulls"}
        return
    pulls.append({"t": time.time(), "run": rec["run"]})
    save(p, pulls)
    t_ask = dev.now()
    ask("Bitte jetzt das Netzwerkkabel am Board (RJ45) ziehen. USB bleibt dran. "
        "Ich melde mich nach 30 Sekunden zum Wiedereinstecken.")
    down = dev.wait(lambda r: r.get("event") == "eth_link" and r.get("up") is False, 900, since=t_ask)
    if not down:
        rec["pull"] = {"asked_s": round(t_ask, 1), "link_down": None}
        return
    while dev.now() < down["_t"] + 30:
        time.sleep(0.2)
    t_back = dev.now()
    ask("Danke. Bitte das Netzwerkkabel jetzt wieder einstecken.")
    up = dev.wait(lambda r: r.get("event") == "eth_link" and r.get("up") is True, 900, since=t_back)
    ip = dev.wait(lambda r: r.get("event") == "eth_ip" and r.get("up") is True, 900, since=t_back)
    link = dev.wait(lambda r: r.get("event") == "link" and r.get("up") is True, 900, since=t_back)
    print("Kabel wieder da." if ip else "Keine Adresse nach dem Wiedereinstecken.", flush=True)
    rec["pull"] = {"asked_s": round(t_ask, 1), "down_s": down["_t"], "asked_back_s": round(t_back, 1),
                   "out_s": round((up["_t"] if up else t_back) - down["_t"], 1),
                   "link_up_s": up and up["_t"], "ip_s": ip and ip["_t"], "tor_link_s": link and link["_t"],
                   "ip_after_plug_s": ip and up and round(ip["_t"] - up["_t"], 2)}


def run(root, label, name, mode, cold, pull_after, minutes):
    folder = root / "runs" / name
    folder.mkdir(parents=True)
    installed = read(root / "installed.json")
    require(installed["matched"] == label, "installed image differs")
    ids = read(root / "matched" / label / "identity.json")
    n = reserve(root, name)
    byte = mode | (0x80 if cold else 0)
    rec = {"run": name, "label": label, "mode": mode, "cold": cold, "attempt": n, "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    dev = Device(folder, ids)
    threading.Thread(target=dev.reader, daemon=True).start()

    def send():
        if not dev.sent:
            dev.sent = True
            time.sleep(0.2)
            dev.port.write(record(byte))
    dev.on_input = send
    dev.reset()
    ready = dev.wait(ev("ready"), 600)
    rec["ready"] = ready and {"s": ready["_t"], "since_start_ms": ready.get("since_start_ms"),
                              "bootstrap_ms": ready.get("bootstrap_ms")}
    if ready and pull_after is not None:
        while dev.now() < ready["_t"] + 60 * pull_after and not dev.panic:
            time.sleep(1)
        pull(root, dev, rec)
    end = time.monotonic() + 60 * minutes
    while time.monotonic() < end and not dev.panic and not dev.unexplained:
        if dev.find(ev("result")):
            break
        time.sleep(1)
    time.sleep(3)
    dev.stop = True
    time.sleep(0.5)
    dev.port.close()
    rows = dev.rows
    pick = lambda name: [r for r in rows if r.get("event") == name]  # noqa: E731
    rec.update({
        "boots": dev.boots, "panic": dev.panic, "unexplained_restart": dev.unexplained,
        "radio": pick("radio"), "dhcp": pick("dhcp"), "netcount": pick("netcount"), "d4": pick("d4"),
        "udp_other": pick("udp_other"), "eth_link": pick("eth_link"), "eth_ip": pick("eth_ip"), "link": pick("link"),
        "link_summary": pick("link_summary"), "result": pick("result"), "final": pick("final"), "summary": pick("summary"),
        "updates": pick("update"), "saves": [r for r in rows if r.get("event") in ("dir_saved", "dir_save_error")],
        "streams": [r for r in rows if r.get("event") in ("exit_stream", "onion_stream", "onion_phases", "stream_error",
                                                          "stream_first_failure")],
        "guards": [{k: r.get(k) for k in ("event", "present", "same_as_loaded", "sample", "confirmed", "_t")}
                   for r in rows if r.get("event") in ("guards_loaded", "guards_after_first_stream")],
        "slots": pick("slot"), "dir_loaded": pick("dir_loaded"), "bootstrap": pick("bootstrap"),
        "tor_events": [r for r in rows if r.get("event") in ("start", "state_open", "constructed", "error", "state_refused", "clock_refused")],
        "phases": [r for r in rows if r.get("event") == "phase"],
        "dirreq": dev.dirreq,
        "other_events": sorted({r.get("event") for r in rows if r.get("event")}),
    })
    save(folder / "receipt.json", rec)
    print(json.dumps({k: rec[k] for k in ("run", "ready", "panic", "unexplained_restart", "result")}, default=str))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("private", type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backup")
    s = sub.add_parser("stage"); s.add_argument("label"); s.add_argument("build")
    s = sub.add_parser("install"); s.add_argument("label")
    s = sub.add_parser("erase"); s.add_argument("--state", action="store_true"); s.add_argument("--dir", action="store_true")
    s = sub.add_parser("run"); s.add_argument("label"); s.add_argument("name"); s.add_argument("mode", type=int, choices=[0, 7, 8])
    s.add_argument("--cold", action="store_true"); s.add_argument("--pull-after-min", type=float)
    s.add_argument("--minutes", type=float, default=20)
    a = p.parse_args()
    root = a.private
    if a.cmd == "backup":
        board(root, "backup")
    elif a.cmd == "stage":
        stage(root, a.label, a.build)
    elif a.cmd == "install":
        board(root, "install", "--candidate", root / "matched" / a.label)
        save(root / "installed.json", {"matched": a.label})
    elif a.cmd == "erase":
        board(root, "erase", *(["--state"] if a.state else []), *(["--dir"] if a.dir else []))
    elif a.cmd == "run":
        run(root, a.label, a.name, a.mode, a.cold, a.pull_after_min, a.minutes)


if __name__ == "__main__":
    main()
