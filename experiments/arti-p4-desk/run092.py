"""#092 COM8 runner (LAB ONLY): the headless desk image against SimpleX CLIs.

  backup                      once: private copies before #092 (board092.py)
  stage LABEL BUILD           copy a built image into PRIVATE/matched/LABEL
  install LABEL               write table and app (nvs_keep, phy_init, core NVS checked)
  erase [--state] [--dir]     for a cold start only
  run LABEL SCENARIO RUN

Scenarios (the board gets nothing from the PC: no record, no time, no Wi-Fi)
  warm   hard reset; clock, Tor ready, contacts A and B back, one message each
         way on A; waits for the snapshot of the bootstrap's consensus (A1)
  cold   as warm after `erase --state --dir`; the console asks for an
         explicit cold start ("torcold": empty Guard state provisioned)
  power  C1: Sascha unplugs the USB cable for 10 s (asked in German); CLI A
         sends while the board is off; time from power on to the first
         message delivered, then one each way on A and B
  c2     C2: one each way on A (exit), then the board joins an invitation of
         CLI D, whose relay is the onion relay by its onion address only (CLI
         through the Tor Expert Bundle); two each way on D
  soak   C3: 4 h from a warm start, a message every 5 min each way
         (contacts A and B alternate), one Ethernet cable pull (asked in
         German), directory updates and the clock re-estimate counted

#094, onion only (an image built with relay-onion.defaults and -ExitOff: the
core's queues on our onion relay by its onion address, no exit try at all;
the PC's Tor takes onion traffic only, CLIs A and B are not started)
  c2o    the board joins an invitation of CLI F (new profile, relay by its
         onion address only) and invites CLI G (new profile, relay listing
         both hosts); two each way on F and G; a link loss of 30 s with two
         messages to each sent while it is down; tt count before and after
  attach #095: no reset and no bootstrap: the running board (it reconnects by
         itself after a relay restart); one exchange with each of the pair
  soako  4 h, a message every 5 min each way (F and G alternate), the link
         loss in software after 100 min, updates and the re-estimate counted

The PC's clock is read only as the reference for the clock error (stamped
on each line's arrival) and is never sent. Limits: at most 30 board
bootstraps, 60 s apart (ledger PRIVATE/attempts.json). Captures, CLI
databases, links and texts stay in PRIVATE; the receipt holds numbers and
hashes only and is the input of summarize092.py.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from board092 import ELF, FILES, layout  # noqa: E402

# #098: Sascha granted 6 more bootstraps for #098 (the ledger goes past 30; keep counting).
# #099: 6 more (ledger at 31 when #099 started).
# #100: 6 more (ledger at 37 when #100 started).
# #101: 6 more (ledger at 43 when #101 started).
# #102: 4 more (ledger at 48 when #102 started).
# #103: 6 more (ledger at 52 when #103 started).
# #104: 2 more (ledger at 58 when #104 started).
# #105: 4 more (ledger at 60 when #105 started).
# #106: 6 more (ledger at 64 when #106 started).
# #107: 4 more (ledger at 69 when #107 started).
# #107: 5 more, granted after the first four (ledger at 73).
# #109: 8 cold and 6 warm starts (ledger at 78 when #109 started); every boot
# counts, the two of an install (its reset and the reset on port open) as warm.
# #110: 4 warm and 2 cold starts (ledger at 87 when #110 started).
LIMIT = 288  # #172: 270 after #171, plus 10 cold and 8 warm at most; #171: 267 after #170, plus 12 cold and 6 warm at most; #170: 264 after #169, plus 12 cold and 8 warm at most (restarts inside a boot are not counted); #169: 256 after #168, plus 12 cold and 10 warm at most; #168: 254 after #167, plus 7 cold and 6 warm at most; #167: 251 after #163, plus 2 cold and 12 warm (+1: the reset after the directory copy); #162: 247 after #161, plus 3 cold and 4 warm; #161: 244 after #160, plus 3 cold and 5 warm at most; #160: 238 after #159, plus 4 cold and 6 warm; #158: 232 after #157, plus 4 cold and 6 warm; #151: 224 after #147 (+1 cold, +2 warm); #147: 225 -- #147: 221 after #143, plus 2 cold and 2 warm; #140: 214 after #138, plus 2 cold and 2 warm; #138: 214; #138: 210 after #136, plus 2 cold and 2 warm; #136: 206 after #134, plus 2 cold and 2 warm; #134: 201 after #132 (#133 had no board), plus 3 cold and 4 warm; #132: 196 after #128 (#130, #131 had no board), plus 3 cold and 3 warm; #128: 190 after #126 (#127 had no board), plus 3 cold and 3 warm; #126: 186 after #124 (#125 had no board), plus 3 cold and 3 warm; #124: 181 after #123, plus 3 cold and 4 warm; #123: 175 after #122, plus 3 cold and 4 warm; #122: 171 after #121, plus 3 cold and 4 warm; #121: 170 after #120, plus 1 cold and 5 warm; #120: 159 after #119, plus 4 cold and 7 warm (6 + 1 for the save proof); #113: 103 after #112, plus 4 cold and 10 warm starts; #114: 116 after #113, plus 4 + 10; #114 follow-up: 124 after #114, plus 1 cold and 2 warm; #115: 126 after #114 follow-up, plus 4 cold and 8 warm; #117: 138 after #115, plus 3 cold and 8 warm; #118: 142 after #117, plus 3 cold and 8 warm; #119: 149 after #118, plus 3 cold and 6 warm (+1: entry 150 was booked with the board held in the ROM loader, no start)
CLI_EXE = "D:/SimpleGo/tools/simplex-chat-7.1.5/simplex-chat.exe"
# C2's CLI: Tor Expert Bundle 16.0.4 for Windows (signature checked in #086), client only.
TOR_EXE = "D:/t86/torbundle/bundle/tor/tor.exe"
TORRC = "D:/t86/torbundle/torrc"
TOR_SOCKS = 9056
COPY = list(FILES.values()) + ["flasher_args.json", ELF, "sg_desk_device.map", "config/sdkconfig.json"]
MINUTES = {"attach": 20, "warm": 25, "cold": 30, "power": 35, "c2": 50, "c2b": 60, "soak": 260, "c2o": 60, "soako": 260}
ONION_ONLY = ("c2o", "soako", "attach")
LOGS = [("rx_dead", re.compile(r"\((\d+)\) PING: No answer for (\d+) s after a command: receive direction dead")),
        ("rot_dead", re.compile(r"\((\d+)\) \S+: \[ROT\] no answer for (\d+) s after a command")),
        ("conn_lost", re.compile(r"\((\d+)\) \S+: NET: Connection lost \(error (-?\d+)\)")),
        ("rcpt", re.compile(r"\((\d+)\) RCPT: vv Receipt matched! contact \[(\d+)\]")),
        ("rcpt_unknown", re.compile(r"\((\d+)\) RCPT: Receipt for unknown msg_id=\d+ of contact \[(\d+)\]")),
        ("tt_count", re.compile(r"TEST count: direct (\d+) \(onion (\d+)\), tor (\d+) \(onion (\d+)\)"))]
# #094: rows stamped with the PC's time of arrival (a stall's time).
STAMPED = ("exit_path", "linkloss", "eth_link", "eth_ip")
CLOCK_EVENTS = ("clock_start", "clock_probe", "clock_set", "clock_ready", "tor_ready", "tick_clock", "clock_reestimate",
                "clock", "clock_not_set", "clock_gate")


def require(condition, message):
    if not condition:
        raise SystemExit(f"FAIL {message}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(p):
    return json.loads(Path(p).read_text())


def save(p, data):
    Path(p).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")


def fnv64(text):
    h = 1469598103934665603
    for b in text.encode():
        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def board(root, step, *options):
    cfg = read(root / "app.json")
    cmd = [sys.executable, "-B", str(HERE / "board092.py"), step, str(root), "--identity-log", cfg["identity_log"],
           *map(str, options)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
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
    ids = {"app_sha256": sha((dest / FILES["0x10000"]).read_bytes()), "elf_sha256": sha((dest / ELF).read_bytes()),
           "app_bytes": (dest / FILES["0x10000"]).stat().st_size}
    save(dest / "identity.json", ids)
    print(json.dumps(ids))


def reserve(root, label):
    p = root / "attempts.json"
    data = read(p) if p.exists() else {"board": []}
    require(len(data["board"]) < LIMIT, "board bootstrap budget exhausted")
    if data["board"]:
        wait = 60 - (time.time() - data["board"][-1]["t"])
        if wait > 0:
            time.sleep(wait)
    data["board"].append({"t": time.time(), "label": label})
    save(p, data)
    return len(data["board"])


def token():
    return "t092-" + os.urandom(6).hex()


ASK = None
# #095: the onion pair's contact keys, the soak's hours and the link loss minute.
OPTS = {"pair": ("F", "G"), "hours": 4.0, "loss_min": 100.0, "at": []}


def say(text):
    """A request to Sascha (German): on the runner's console and in RUN/ask.txt
    (the operator relays it to the chat)."""
    print(f"\n>>> {text}\n", flush=True)
    if ASK:
        with ASK.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {text}\n")


class Device:
    """COM8: lines in a reader thread, rows parsed; console lines written."""

    def __init__(self, folder, ids):
        import serial
        self.serial = serial
        self.ids = ids
        self.out = (folder / "device.uart").open("xb", buffering=0)
        self.rows, self.links = [], []
        self.lock = threading.Lock()
        self.start = time.monotonic()
        self.boots, self.panic, self.unexplained = [], False, None
        self.expect_boot = True
        self.seen_seq = set()
        self.port = None
        self.stop = False
        self.hold = False   # power cycle: the runner reopens the port itself
        self.open()

    def open(self):
        p = self.serial.Serial(port=None, baudrate=115200, timeout=0.05)
        p.dtr = p.rts = False
        p.port = "COM8"
        p.open()
        self.port = p

    def now(self):
        return time.monotonic() - self.start

    def reset(self):
        from esptool.reset import HardReset
        self.expect_boot = True
        self.port.reset_input_buffer()
        HardReset(self.port)()

    def write(self, line):
        data = (line + "\n").encode()
        for i in range(0, len(data), 64):
            self.port.write(data[i:i + 64])
            time.sleep(0.01)

    def reader(self):
        buf = bytearray()
        while not self.stop:
            try:
                if self.port is None or not self.port.is_open:
                    time.sleep(0.05)
                    continue
                chunk = self.port.read(self.port.in_waiting or 1)
            except Exception:  # noqa: BLE001 - a closed or vanished port (reset, power cycle)
                # A reset re-enumerates COM8: reopen at once without moving DTR or RTS (#084).
                time.sleep(0.05)
                if self.hold:
                    continue
                try:
                    self.port.close()
                    self.port.open()
                except Exception:  # noqa: BLE001
                    pass
                continue
            if not chunk:
                continue
            self.out.write(chunk)
            buf.extend(chunk)
            while b"\n" in buf:
                raw, _, rest = bytes(buf).partition(b"\n")
                buf[:] = rest
                self.line(raw.strip().decode("utf-8", "replace"), time.time_ns() // 1000000)

    def line(self, line, ref_ms):
        t = self.now()
        if line.startswith("SG27 ") and '"event":"reset_reason"' in line:
            self.boots.append({"s": round(t, 3), "reset_reason": json.loads(line[5:])["code"]})
        if line.startswith("SG27 ") and '"event":"boot"' in line:
            row = json.loads(line[5:])
            if not self.expect_boot:
                self.unexplained = {"s": round(t, 3)}
            self.expect_boot = False
            self.boot_ok = row["elf_sha256"] == self.ids["elf_sha256"]
        if "Guru Meditation" in line or "abort() was called" in line:
            self.panic = True
        # Core log lines (b329744): receive watch, lost connections, receipts per
        # contact, opens by transport. Indexes and counts only.
        for kind, rx in LOGS:
            m = rx.search(line)
            if m:
                with self.lock:
                    self.rows.append({"event": kind, "_t": round(t, 3), "_p": "LOG", "v": [int(x) for x in m.groups()]})
        for prefix in ("SG92 ", "SG82 ", "SG88 ", "SG27 ", "SG96 ", "SG103 ", "SG104 ", "SG105 ", "SG106 ", "SG107 ", "SG167 "):
            if line.startswith(prefix + "{"):
                try:
                    row = json.loads(line[len(prefix):])
                except ValueError:
                    return
                row["_t"] = round(t, 3)
                row["_p"] = prefix.strip()
                if row.get("event") in CLOCK_EVENTS or row.get("event") in STAMPED:
                    # The PC's clock as the reference only: stamped here, never sent.
                    row["_ref_ms"] = ref_ms
                with self.lock:
                    self.rows.append(row)
                return
        if line.startswith("SG92 LINK ") or line.startswith("SG92 LINKFULL "):
            kind, _, link = line[5:].partition(" ")
            with self.lock:
                self.links.append((t, kind, link))

    def find(self, pred, since=0.0):
        with self.lock:
            return [r for r in self.rows if r["_t"] >= since and pred(r)]

    async def wait(self, pred, timeout, since=0.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.panic or self.unexplained:
                return None
            hit = self.find(pred, since)
            if hit:
                return hit[0]
            await asyncio.sleep(0.2)
        return None

    async def wait_link(self, since, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self.lock:
                got = [x for x in self.links if x[0] >= since]
            short = [x for x in got if x[1] == "LINK"]
            full = [x for x in got if x[1] == "LINKFULL"]
            if short and (full or time.monotonic() > end - timeout + 20):
                return short[0][2], (full[0][2] if full else None)
            await asyncio.sleep(0.5)
        return None, None


class Cli:
    """A SimpleX CLI (simplex-chat -p) driven through its WebSocket API (#086)."""

    def __init__(self, name, folder, port, servers=None, socks=None):
        self.name, self.port = name, port
        self.events, self.corr = [], 0
        folder.mkdir(parents=True, exist_ok=True)
        args = [CLI_EXE, "-d", str(folder / "db"), "--user-display-name", name, "-p", str(port), "-y",
                "--tcp-timeout", "45"]
        # Servers are stored in the profile: only a new profile gets -s (#086 d5-r1).
        if servers and not (folder / "db_chat.db").exists():
            args += ["-s", servers]
        if socks:
            args += ["--socks-proxy", f"127.0.0.1:{socks}", "--socks-mode", "onion"]
        self.args = args
        self.log = (folder / "cli.log").open("ab")
        self.ws = None
        self.replies = {}
        self.drops = []
        self.spawn()

    def spawn(self):
        self.proc = subprocess.Popen(list(self.args), stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        if "-s" in self.args:
            i = self.args.index("-s")
            del self.args[i:i + 2]

    async def revive(self):
        code = self.proc.poll()
        self.drops.append({"t": round(time.monotonic(), 1), "exit": code})
        if code is not None:
            self.spawn()
        self.ws = None
        await self.connect()

    async def connect(self):
        import websockets
        for _ in range(90):
            try:
                self.ws = await websockets.connect(f"ws://127.0.0.1:{self.port}", max_size=None)
                break
            except OSError:
                await asyncio.sleep(1)
        require(self.ws is not None, f"CLI {self.name} API")
        self.task = asyncio.create_task(self.pump())

    async def pump(self):
        import websockets
        ws = self.ws
        try:
            async for msg in ws:
                r = json.loads(msg)
                r["_t"] = time.monotonic()
                if r.get("corrId"):
                    self.replies[r["corrId"]] = r
                else:
                    self.events.append(r)
        except websockets.exceptions.ConnectionClosed:
            pass
        if self.ws is ws:
            self.ws = None

    async def alive(self):
        if self.ws is None:
            await self.revive()

    async def cmd(self, text, timeout=120):
        import websockets
        self.corr += 1
        cid = str(self.corr)
        for attempt in (0, 1):
            await self.alive()
            try:
                await self.ws.send(json.dumps({"corrId": cid, "cmd": text}))
                break
            except websockets.exceptions.ConnectionClosed:
                self.ws = None
                if attempt:
                    raise
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cid in self.replies:
                return self.replies.pop(cid)["resp"]
            await asyncio.sleep(0.1)
        return None

    def find(self, kind, since=0.0):
        return [e for e in self.events if e["_t"] >= since and e.get("resp", {}).get("type") == kind]

    async def wait(self, kind, pred, timeout, since=0.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for e in self.find(kind, since):
                if pred(e["resp"]):
                    return e
            await asyncio.sleep(0.2)
        return None

    async def close(self):
        try:
            if self.ws:
                await self.ws.close()
        finally:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def texts_in(resp):
    out = []
    for it in resp.get("chatItems", []):
        ci, info = it.get("chatItem", {}), it.get("chatInfo", {})
        c = ci.get("content", {})
        if c.get("type") == "rcvMsgContent":
            out.append((info.get("contact", {}).get("contactId"), c.get("msgContent", {}).get("text")))
    return out


def rcvd_in(resp):
    out = []
    for it in resp.get("chatItems", []):
        ci = it.get("chatItem", {})
        if ci.get("meta", {}).get("itemStatus", {}).get("type") == "sndRcvd":
            out.append(ci.get("content", {}).get("msgContent", {}).get("text"))
    return out


async def cli_send(cli, contact_id, text):
    body = json.dumps([{"msgContent": {"type": "text", "text": text}}])
    return await cli.cmd(f"/_send @{contact_id} json {body}", 60)


async def exchange(dev, cli, slot, contact_id, rec, tag, receipts_wait=120):
    """One message each way on (device slot, CLI contact). Times in ms (#086)."""
    row = {"tag": tag, "slot": slot, "cli": cli.name, "at_s": round(dev.now(), 1)}
    text = token()
    t0 = time.monotonic()
    s0 = dev.now()
    rec.setdefault("_sent", []).append(("d2c", fnv64(text), tag))
    dev.write(f"msg {slot} {text}")
    # The core's delivery event carries the message's sequence number only: its
    # contact index is always 0 (#094 finding; #092 matched it to the slot, so only
    # slot 0 ever found its row). One message is in flight here: the first new seq.
    first = await dev.wait(lambda r: r.get("event") == "delivery" and r.get("seq") not in dev.seen_seq, 300, s0)
    seq = first["seq"] if first else None
    if seq is not None:
        dev.seen_seq.add(seq)
    got = await cli.wait("newChatItems", lambda r: any(t == text for _, t in texts_in(r)), 300, t0)
    row["d2c_ms"] = round((got["_t"] - t0) * 1000) if got else None
    failed = dev.find(lambda r: r.get("event") == "delivery" and r.get("seq") == seq and r.get("st") == 3, s0) if seq else []
    row["d2c_marked_failed"] = bool(failed)
    if seq is not None:
        rc = await dev.wait(lambda r: r.get("event") == "delivery" and r.get("seq") == seq and r.get("st") == 2,
                            receipts_wait, s0)
        row["d2c_receipt_ms"] = round((rc["_t"] - s0) * 1000) if rc else None
    text2 = token()
    t1 = time.monotonic()
    s1 = dev.now()
    rec["_sent"].append(("c2d", fnv64(text2), tag))
    await cli_send(cli, contact_id, text2)
    inn = await dev.wait(lambda r: r.get("event") == "msg" and not r.get("out") and r.get("h") == fnv64(text2), 300, s1)
    row["c2d_ms"] = round((inn["_t"] - s1) * 1000) if inn else None
    rr = await cli.wait("chatItemsStatusesUpdated", lambda r: text2 in rcvd_in(r), receipts_wait, t1)
    row["c2d_receipt_ms"] = round((rr["_t"] - t1) * 1000) if rr else None
    row["ok"] = all(row.get(k) is not None for k in ("d2c_ms", "c2d_ms"))
    rec["messages"].append(row)
    print(json.dumps(row), flush=True)
    return row


def streams(dev, since=0.0):
    rows = dev.find(lambda r: r.get("event") == "stream_open", since)
    ok = [r for r in rows if r.get("rc") == 0]
    return {"opens": len(rows), "ok": len(ok), "failed": len(rows) - len(ok),
            "fail_by_rc": {str(c): sum(1 for r in rows if r.get("rc") == c) for c in {r.get("rc") for r in rows} if c != 0},
            "onion": sum(1 for r in ok if r.get("onion")), "blocked": len(dev.find(lambda r: r.get("event") == "stream_blocked", since))}


def clock_rows(dev, since=0.0):
    """Clock error against the PC reference (runner-side only)."""
    out = []
    for r in dev.find(lambda r: r.get("event") in CLOCK_EVENTS, since):
        utc = r.get("utc_ms")
        if utc is None and isinstance(r.get("clock"), dict):
            utc = r["clock"].get("utc_ms")
        if utc is None:
            continue
        out.append({"event": r["event"], "_t": r["_t"], "err_ms": utc - r["_ref_ms"],
                    "ready": r.get("ready", (r.get("clock") or {}).get("ready"))})
    return out


async def link_loss(dev, rec, targets, t0, secs=30):
    """PHY down for secs (console "linkloss"); while it is down the board sends two
    messages to each target. Do they arrive once and in order after the link is back?"""
    s = dev.now()
    dev.write(f"linkloss {secs}")
    down = await dev.wait(lambda r: r.get("event") == "eth_link" and r.get("up") is False, 60, s)
    sent = []
    for cli, c in targets:
        for i in range(2):
            text = token()
            sent.append((cli, text, i))
            rec.setdefault("_sent", []).append(("d2c", fnv64(text), f"loss-{cli.name}-{i}"))
            dev.write(f"msg {c['slot']} {text}")
            await asyncio.sleep(2)
    t_sent = time.monotonic()
    up = await dev.wait(lambda r: r.get("event") == "eth_ip" and r.get("up") is True, 300, s)
    res = []
    for cli, c in targets:
        mine = [t for x, t, _ in sent if x is cli]
        end = time.monotonic() + 600
        while time.monotonic() < end:
            seen = [t for e in cli.find("newChatItems", t_sent - 5) for _, t in texts_in(e["resp"]) if t in mine]
            if all(t in seen for t in mine):
                break
            await asyncio.sleep(2)
        seen = [t for e in cli.find("newChatItems", t_sent - 5) for _, t in texts_in(e["resp"]) if t in mine]
        mono_up = time.monotonic() - (dev.now() - up["_t"]) if up else None
        last = max((e["_t"] for e in cli.find("newChatItems", t_sent - 5)
                    if any(t in mine for _, t in texts_in(e["resp"]))), default=None)
        res.append({"cli": cli.name, "sent": len(mine), "arrived": sum(1 for t in mine if t in seen),
                    "once": all(seen.count(t) == 1 for t in mine), "in_order": [t for t in seen if t in mine] == mine,
                    "last_arrival_after_ip_s": round(last - mono_up, 1) if last and mono_up else None})
    rec["link_loss"] = {"at_s": round(s - t0, 1), "down_seen": down is not None,
                        "ip_back_after_down_s": round(up["_t"] - down["_t"], 1) if down and up else None, "targets": res}
    print(json.dumps(rec["link_loss"]), flush=True)


async def wait_port(present, timeout):
    from serial.tools import list_ports
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if any(p.device == "COM8" for p in list_ports.comports()) == present:
            return True
        await asyncio.sleep(0.1)
    return False


async def ready_after(dev, rec, t0, label="tor_ready"):
    ready = await dev.wait(lambda r: r.get("event") == "tor_ready", 20 * 60, t0)
    rec["tor_ready_s"] = round(ready["_t"] - t0, 1) if ready else None
    rec["tor_ready"] = {k: ready.get(k) for k in ("warm", "since_start_ms", "bootstrap_ms", "connects")} if ready else None
    cs = dev.find(lambda r: r.get("event") == "clock_set", t0)
    rec["clock_set"] = ({k: cs[0].get(k) for k in ("warm", "probe_ms", "since_start_ms", "guard_sources", "fallback_sources", "connects")}
                        | {"agree": cs[0]["clock"].get("agree"), "spread_ms": cs[0]["clock"].get("spread_ms"),
                           "start": cs[0]["clock"].get("start"), "s": round(cs[0]["_t"] - t0, 1)}) if cs else None
    cr = dev.find(lambda r: r.get("event") == "clock_ready", t0)
    rec["clock_ready"] = {"waited_ms": cr[0].get("waited_ms"), "floor_raised": cr[0].get("floor_raised")} if cr else None
    st = dev.find(lambda r: r.get("event") == "clock_start", t0)
    rec["clock_start"] = {k: st[0].get(k) for k in ("floor_above_snapshot_s",)} | {
        "floor_behind_s": round((st[0]["_ref_ms"] - st[0]["clock"]["floor_s"] * 1000) / 1000)} if st else None
    rec["probe_rounds"] = [{"round": r.get("round"), "mode": r.get("mode", "fallbacks"), "kind": r.get("kind"), "tried": r.get("tried"),
                            "ok": sum(1 for x in r.get("results", []) if x.get("ok")), "accepted": r.get("accepted")}
                           for r in dev.find(lambda r: r.get("event") == "clock_probe", t0)]
    return ready is not None


async def contacts(dev, rec):
    dev.write("contacts")
    await asyncio.sleep(2)
    rec["contacts"] = next(iter(dev.find(lambda r: r.get("event") == "contacts")[-1:]), None)


def pairs_of(root, names):
    out = []
    for n, port in names:
        f = root / "cli" / f"{n}.json"
        if f.exists():
            out.append((n, port, read(f)))
    return out


async def board_joins(dev, rec, cli, key, cli_root):
    """The board joins an invitation of the CLI (the c2 path of #092)."""
    inv = await cli.cmd("/c", 300) or {}
    link = (inv.get("connLinkInvitation") or {})
    link = link.get("connShortLink") or link.get("connFullLink")
    require(link, f"CLI {cli.name} invitation")
    tc = time.monotonic()
    s = dev.now()
    dev.write(f"link {link}")
    pv = await dev.wait(lambda r: r.get("event") in ("link_preview", "link_error"), 300, s)
    dev.write("join")
    known = {x["c"] for x in (rec["contacts"] or {}).get("slots", [])}
    done = await dev.wait(lambda r: r.get("event") == "connect_done" and r.get("c") not in known, 600, s)
    cc = await cli.wait("contactConnected", lambda r: True, 300, tc)
    rec[f"contact_{key}"] = {"path": "board joins", "preview": pv.get("event") if pv else None,
                             "device_slot": done.get("c") if done else None,
                             "connect_s": round(done["_t"] - s, 1) if done else None, "cli_connected": cc is not None}
    print(json.dumps(rec[f"contact_{key}"]), flush=True)
    if done and cc:
        c = {"contactId": cc["resp"]["contact"]["contactId"], "slot": done["c"]}
        save(cli_root / f"lab{key}.json", c)
        return c
    return None


async def board_invites(dev, rec, cli, key, cli_root):
    """The board invites, the CLI joins (the d2-r2 path of #087): at most three
    tries, 20 s apart."""
    s = dev.now()
    dev.write("invite")
    short, full = await dev.wait_link(s, 300)
    require(short, "no invitation from the board")
    tc = time.monotonic()
    resp_types = []
    for link in [short, full or short, full or short]:
        resp = await cli.cmd(f"/c {link}", 300)
        resp_types.append((resp or {}).get("type"))
        if resp_types[-1] in ("sentConfirmation", "sentInvitation"):
            break
        await asyncio.sleep(20)
    known = {x["c"] for x in (rec["contacts"] or {}).get("slots", [])}
    done = await dev.wait(lambda r: r.get("event") == "connect_done" and r.get("c") not in known, 600, s)
    cc = await cli.wait("contactConnected", lambda r: True, 300, tc)
    rec[f"contact_{key}"] = {"path": "board invites", "join_resp": resp_types,
                             "device_slot": done.get("c") if done else None,
                             "connect_s": round(done["_t"] - s, 1) if done else None, "cli_connected": cc is not None}
    print(json.dumps(rec[f"contact_{key}"]), flush=True)
    if done and cc:
        c = {"contactId": cc["resp"]["contact"]["contactId"], "slot": done["c"]}
        save(cli_root / f"lab{key}.json", c)
        return c
    return None


async def tt_count(dev, rec, tag):
    s = dev.now()
    dev.write("tt count")
    dev.write("exitpath")
    row = await dev.wait(lambda r: r.get("event") == "tt_count", 20, s)
    ex = await dev.wait(lambda r: r.get("event") == "exit_path" and r.get("tag") == "status", 20, s)
    rec.setdefault("tt", []).append({"tag": tag, "s": round(s, 1), "count": row["v"] if row else None,
                                     "exit_path": {k: ex.get(k) for k in ("on", "reason", "tries", "failed", "refused_budget",
                                                                          "refused_off")} if ex else None})
    print(json.dumps(rec["tt"][-1]), flush=True)


def exit_summary(dev, t0):
    """#094: exit tries of the board (each try counts), their most in any 10 min,
    local refusals and a stall with the PC's time."""
    tries = [r["_t"] for r in dev.find(lambda r: r.get("event") == "exit_try", t0)]
    most = max((sum(1 for x in tries if t <= x < t + 600) for t in tries), default=0)
    rows = dev.find(lambda r: r.get("event") == "exit_path", t0)
    stall = [r for r in rows if r.get("tag") == "stall"]
    return {"tries": len(tries), "most_in_10min": most,
            "refused_budget": sum(1 for r in rows if r.get("tag") == "refused_budget"),
            "refused_off": sum(1 for r in rows if r.get("tag") == "refused_off"),
            "stall_at": time.strftime("%H:%M:%S", time.localtime(stall[0]["_ref_ms"] / 1000)) if stall else None,
            "last": {k: rows[-1].get(k) for k in ("on", "reason", "tries", "failed", "refused_budget", "refused_off")} if rows else None}


async def scenario(root, label, name, run_label, folder, relays):
    ids = read(root / "matched" / label / "identity.json")
    dev = Device(folder, ids)
    threading.Thread(target=dev.reader, daemon=True).start()
    rec = {"label": run_label, "image": label, "scenario": name, "elf_sha256": ids["elf_sha256"], "messages": []}
    clis, tor = [], None
    cli_root = root / "cli"
    onion_only = name in ONION_ONLY
    rec["onion_only"] = onion_only
    try:
        a = b = cli_a = cli_b = None
        if not onion_only:
            a = read(cli_root / "labA.json")
            b = read(cli_root / "labB.json")
            cli_a = Cli("labA", cli_root / "A", 5301)
            cli_b = Cli("labB", cli_root / "B", 5302)
            clis += [cli_a, cli_b]
            await cli_a.connect()
            await cli_b.connect()
        if name in ("c2", "c2b") or onion_only or (name == "soak" and (cli_root / "labD.json").exists()):
            log = (folder / "tor.log").open("wb")
            # #094: onion only, the PC's Tor refuses every exit stream (OnionTrafficOnly).
            socks = ["SocksPort", f"127.0.0.1:{TOR_SOCKS} OnionTrafficOnly"] if onion_only else []
            tor = subprocess.Popen([TOR_EXE, "-f", TORRC, *socks, "Log", "notice stdout"], stdout=log, stderr=subprocess.STDOUT)
            for _ in range(600):
                if b"Bootstrapped 100%" in Path(log.name).read_bytes():
                    break
                await asyncio.sleep(1)
            require(b"Bootstrapped 100%" in Path(log.name).read_bytes(), "PC Tor Expert Bundle")
        if name == "power":
            # C1: the board is switched off by Sascha; CLI A sends while it is off.
            rec["attempt"] = reserve(root, run_label)
            dev.hold = True
            dev.port.close()
            say("Bitte jetzt das USB-Kabel des Boards abziehen (COM8, das Waveshare-Board) und 10 Sekunden warten.")
            require(await wait_port(False, 24 * 3600), "COM8 did not go away")
            t_off = time.monotonic()
            pre = token()
            rec.setdefault("_sent", []).append(("c2d", fnv64(pre), "c1-while-off"))
            await cli_send(cli_a, a["contactId"], pre)
            while time.monotonic() - t_off < 10:
                await asyncio.sleep(0.2)
            say("Danke. Bitte das USB-Kabel jetzt wieder einstecken.")
            require(await wait_port(True, 24 * 3600), "COM8 did not come back")
            t_on = dev.now()
            for _ in range(100):
                try:
                    dev.open()
                    break
                except Exception:  # noqa: BLE001 - the driver needs a moment after enumeration
                    await asyncio.sleep(0.05)
            dev.hold = False
            rec["power_on_s"] = round(t_on, 3)
            say("Board ist wieder da. Ab hier laeuft alles ohne weiteres Zutun.")
            t0 = t_on
            ok = await ready_after(dev, rec, t0)
            inn = await dev.wait(lambda r: r.get("event") == "msg" and not r.get("out") and r.get("h") == fnv64(pre), 600, t0)
            rec["c1_first_message_in_s"] = round(inn["_t"] - t0, 1) if inn else None
            got = await cli_a.wait("chatItemsStatusesUpdated", lambda r: pre in rcvd_in(r), 120, time.monotonic() - 1000)
            rec["c1_first_receipt_seen"] = got is not None
            if not ok:
                rec["error"] = "no Tor ready after power on"
                return rec
        elif name == "attach" or OPTS.get("attach"):
            # #095: the board keeps running (no reset, no bootstrap booked).
            # #102: --attach does the same for a soak.
            t0 = dev.now()
            dev.expect_boot = False
            rec["attach"] = True
            rec["scenario_attach"] = name
        else:
            if name == "cold":
                rec["attempt"] = reserve(root, run_label)
                dev.reset()
                t0 = dev.now()
                fail = await dev.wait(lambda r: r.get("event") == "tor_failed", 120, t0)
                rec["warm_refused"] = fail is not None
                dev.write("torcold")
            else:
                rec["attempt"] = reserve(root, run_label)
                dev.reset()
                t0 = dev.now()
            if not await ready_after(dev, rec, t0):
                rec["error"] = "no Tor ready"
                return rec
        await asyncio.sleep(20)
        await contacts(dev, rec)
        pairs = [(cli_a, a), (cli_b, b)] if not onion_only else []
        if onion_only:
            await tt_count(dev, rec, "start")
            # #095: OPTS pair (default F and G of #094; H and I on the home relay's onion).
            kf, kg = OPTS["pair"]
            f = read(cli_root / f"lab{kf}.json") if (cli_root / f"lab{kf}.json").exists() else None
            g = read(cli_root / f"lab{kg}.json") if (cli_root / f"lab{kg}.json").exists() else None
            cli_f = Cli(f"lab{kf}", cli_root / kf, 5306, relays["onion"]["uri_board"], socks=TOR_SOCKS)
            cli_g = Cli(f"lab{kg}", cli_root / kg, 5307, relays["onion"]["uri_cli"], socks=TOR_SOCKS)
            clis += [cli_f, cli_g]
            await cli_f.connect()
            await cli_g.connect()
            if f is None and name == "c2o":
                f = await board_joins(dev, rec, cli_f, kf, cli_root)
                await contacts(dev, rec)
            if g is None and name == "c2o":
                g = await board_invites(dev, rec, cli_g, kg, cli_root)
                await contacts(dev, rec)
            pairs = [(cli, c) for cli, c in ((cli_f, f), (cli_g, g)) if c]
        cli_d = None
        if name in ("soak", "c2b") and (cli_root / "labD.json").exists():
            cli_d = Cli("labD", cli_root / "D", 5304, socks=TOR_SOCKS)
            clis.append(cli_d)
            await cli_d.connect()
            if name == "soak":
                pairs.append((cli_d, read(cli_root / "labD.json")))
        if name == "attach":
            for cli, c in pairs:
                await exchange(dev, cli, c["slot"], c["contactId"], rec, f"attach-{cli.name}")
            await tt_count(dev, rec, "end")
        elif name == "c2o":
            for cli, c in pairs:
                for i in range(2):
                    await exchange(dev, cli, c["slot"], c["contactId"], rec, f"c2o-{cli.name}-{i}")
            if pairs:
                await link_loss(dev, rec, pairs, t0)
                await asyncio.sleep(120)   # receipts of the messages sent during the loss
            await tt_count(dev, rec, "end")
        elif name == "power":
            out = token()
            s = dev.now()
            rec["_sent"].append(("d2c", fnv64(out), "c1-first-out"))
            dev.write(f"msg {a['slot']} {out}")
            got = await cli_a.wait("newChatItems", lambda r: any(t == out for _, t in texts_in(r)), 300, time.monotonic() - 1)
            rec["c1_first_message_out_s"] = round(dev.now() - t0, 1) if got else None
            for cli, c in pairs:
                await exchange(dev, cli, c["slot"], c["contactId"], rec, f"c1-{cli.name}")
        elif name in ("warm", "cold"):
            await exchange(dev, cli_a, a["slot"], a["contactId"], rec, f"{name}-A")
            # A1: the consensus of this bootstrap goes to flash (with the floor).
            saved = await dev.wait(lambda r: r.get("event") == "dir_saved", 300, t0)
            rec["dir_saved_s"] = round(saved["_t"] - t0, 1) if saved else None
            rec["dir_saved_floor_ok"] = saved.get("floor_ok") if saved else None
            # A2: connects per start (120 s after ready) and the start rows again.
            await dev.wait(lambda r: r.get("event") == "start_summary" or r.get("event") == "start_connects", 300, t0)
            await asyncio.sleep(3)
        elif name == "c2":
            await exchange(dev, cli_a, a["slot"], a["contactId"], rec, "c2-exit-A")
            # CLI D: a new profile whose relay is the onion relay by its onion address only.
            dpath = cli_root / "D"
            cli_d = Cli("labD", dpath, 5304, relays["onion"]["uri_board"], socks=TOR_SOCKS)
            clis.append(cli_d)
            await cli_d.connect()
            d = read(cli_root / "labD.json") if (cli_root / "labD.json").exists() else None
            if d is None:
                inv = await cli_d.cmd("/c", 300) or {}
                link = (inv.get("connLinkInvitation") or {})
                link = link.get("connShortLink") or link.get("connFullLink")
                require(link, "CLI D invitation")
                td = time.monotonic()
                s = dev.now()
                dev.write(f"link {link}")
                pv = await dev.wait(lambda r: r.get("event") in ("link_preview", "link_error"), 300, s)
                rec["c2_preview"] = pv.get("event") if pv else None
                dev.write("join")
                known = {x["c"] for x in (rec["contacts"] or {}).get("slots", [])}
                done = await dev.wait(lambda r: r.get("event") == "connect_done" and r.get("c") not in known, 600, s)
                cc = await cli_d.wait("contactConnected", lambda r: True, 300, td)
                rec["contact_d"] = {"device_slot": done.get("c") if done else None,
                                    "connect_s": round(done["_t"] - s, 1) if done else None, "cli_connected": cc is not None}
                if done and cc:
                    d = {"contactId": cc["resp"]["contact"]["contactId"], "slot": done["c"]}
                    save(cli_root / "labD.json", d)
            if d:
                for i in range(2):
                    await exchange(dev, cli_d, d["slot"], d["contactId"], rec, f"c2-onion-D-{i}")
            dev.write("report")
            await asyncio.sleep(2)
            rep = next(iter(dev.find(lambda r: r.get("event") == "tor_res")[-1:]), None)
            rec["transport"] = rep.get("transport") if rep else None
        elif name == "c2b":
            dev.write("tt count")
            for i in range(2):
                await exchange(dev, cli_a, a["slot"], a["contactId"], rec, f"c2b-exit-A-{i}")
            d = read(cli_root / "labD.json")
            for i in range(2):
                await exchange(dev, cli_d, d["slot"], d["contactId"], rec, f"c2b-onion-D-{i}")
            # The d2-r2 path: the board invites; CLI E, whose relay lists the DNS and the
            # onion host, joins through the Tor Expert Bundle (contact request, srv=).
            e = read(cli_root / "labE.json") if (cli_root / "labE.json").exists() else None
            cli_e = Cli("labE", cli_root / "E", 5305, relays["onion"]["uri_cli"], socks=TOR_SOCKS)
            clis.append(cli_e)
            await cli_e.connect()
            if e is None:
                s = dev.now()
                dev.write("invite")
                short, full = await dev.wait_link(s, 300)
                require(short, "no invitation from the board")
                te = time.monotonic()
                rec["c2b_join_resp"] = []
                for link in [short, full or short, full or short]:
                    resp = await cli_e.cmd(f"/c {link}", 300)
                    rec["c2b_join_resp"].append((resp or {}).get("type"))
                    if rec["c2b_join_resp"][-1] in ("sentConfirmation", "sentInvitation"):
                        break
                    await asyncio.sleep(20)
                known = {x["c"] for x in (rec["contacts"] or {}).get("slots", [])}
                done = await dev.wait(lambda r: r.get("event") == "connect_done" and r.get("c") not in known, 600, s)
                cc = await cli_e.wait("contactConnected", lambda r: True, 300, te)
                rec["contact_e"] = {"device_slot": done.get("c") if done else None,
                                    "connect_s": round(done["_t"] - s, 1) if done else None, "cli_connected": cc is not None}
                if done and cc:
                    e = {"contactId": cc["resp"]["contact"]["contactId"], "slot": done["c"]}
                    save(cli_root / "labE.json", e)
            if e:
                for i in range(2):
                    await exchange(dev, cli_e, e["slot"], e["contactId"], rec, f"c2b-invite-E-{i}")
            await link_loss(dev, rec, [(cli_a, a), (cli_d, d)] + ([(cli_e, e)] if e else []), t0)
            dev.write("tt count")
            await asyncio.sleep(2)
        elif name in ("soak", "soako"):
            require(pairs, "no contacts for the soak")
            start = time.monotonic()
            k = 0
            pulled = False
            asked = None
            # #102: console lines at given minutes of the soak (e.g. directory updates).
            at = sorted(OPTS["at"])
            while time.monotonic() - start < OPTS["hours"] * 3600:
                while at and time.monotonic() - start >= at[0][0] * 60:
                    _, line = at.pop(0)
                    dev.write(line)
                    rec.setdefault("at_sent", []).append({"line": line, "s": round(dev.now() - t0, 1)})
                cli, c = pairs[k % len(pairs)]
                for x, _ in pairs:
                    await x.alive()
                await exchange(dev, cli, c["slot"], c["contactId"], rec, f"soak-{k}")
                k += 1
                nxt = start + k * 5 * 60
                if asked is None and time.monotonic() - start > OPTS["loss_min"] * 60 and rec["image"] >= "d4":
                    # #092 addendum 2: the link loss in software (PoE ports), with messages
                    # sent while the link is down.
                    asked = dev.now()
                    await link_loss(dev, rec, pairs, t0)
                    pulled = True
                elif asked is None and time.monotonic() - start > OPTS["loss_min"] * 60:
                    # Asked right after an exchange; the messages keep their 5 min rhythm.
                    asked = dev.now()
                    say("Bitte jetzt das Ethernet-Kabel am Board abziehen, 30 Sekunden warten und wieder einstecken.")
                if asked is not None and not pulled:
                    down = dev.find(lambda r: r.get("event") == "eth_link" and r.get("up") is False, asked)
                    up = dev.find(lambda r: r.get("event") == "eth_ip" and r.get("up") is True and down
                                  and r["_t"] > down[0]["_t"], asked)
                    if down and up:
                        rec["cable_pull"] = {"asked_s": round(asked - t0, 1), "down_s": round(down[0]["_t"] - t0, 1),
                                             "ip_back_after_s": round(up[0]["_t"] - down[0]["_t"], 1)}
                        say("Danke, das Kabel ist wieder erkannt.")
                        pulled = True
                while time.monotonic() < nxt:
                    await asyncio.sleep(1)
                    while at and time.monotonic() - start >= at[0][0] * 60:
                        _, line = at.pop(0)
                        dev.write(line)
                        rec.setdefault("at_sent", []).append({"line": line, "s": round(dev.now() - t0, 1)})
            if onion_only:
                await tt_count(dev, rec, "end")
            rec["reestimates"] = [{k2: r.get(k2) for k2 in ("channels", "open", "fresh", "skew_nonzero", "accepted", "code",
                                                              "sources", "agree", "spread_ms", "correction_ms")} | {"s": round(r["_t"] - t0, 1)}
                                  for r in dev.find(lambda r: r.get("event") == "clock_reestimate", t0)]
        dev.write("torcheck")
        await asyncio.sleep(5)
        rec["d4"] = {"lwip": next(iter(dev.find(lambda r: r.get("event") == "d4")[-1:]), None),
                     "targets": next(iter(dev.find(lambda r: r.get("event") == "d4_targets")[-1:]), None)}
        rec["streams"] = streams(dev, t0)
        recv_dev = [r["h"] for r in dev.find(lambda r: r.get("event") == "msg" and not r.get("out"))]
        sent = rec.get("_sent", [])
        texts = [t for cli in clis for e in cli.find("newChatItems") for _, t in texts_in(e["resp"])]
        hashes = [fnv64(t) for t in texts if t]
        rec["once"] = {"c2d_sent": sum(1 for d, _, _ in sent if d == "c2d"),
                       "c2d_once": sum(1 for d, h, _ in sent if d == "c2d" and recv_dev.count(h) == 1),
                       "c2d_dup": sum(1 for d, h, _ in sent if d == "c2d" and recv_dev.count(h) > 1),
                       "d2c_sent": sum(1 for d, _, _ in sent if d == "d2c"),
                       "d2c_once": sum(1 for d, h, _ in sent if d == "d2c" and hashes.count(h) == 1),
                       "d2c_dup": sum(1 for d, h, _ in sent if d == "d2c" and hashes.count(h) > 1),
                       "missing": [{"dir": d, "tag": tag} for d, h, tag in sent
                                   if (recv_dev if d == "c2d" else hashes).count(h) == 0]}
        dev.write("mem")
        dev.write("stacks")
        dev.write("clock")
        await asyncio.sleep(3)
        return rec
    finally:
        rec.pop("_sent", None)
        rec["panic"] = dev.panic
        rec["unexplained_restart"] = dev.unexplained
        rec["boots"] = dev.boots
        rec["seconds"] = round(dev.now(), 1)
        rec["updates"] = [{k: r.get(k) for k in ("kind", "bytes", "dur_ms", "psram_free_before", "lowest_sampled", "largest_after",
                                                 "heap_before", "window_peak", "heap_after", "alloc_failed",
                                                 "watcher_late_max_ms", "watcher_late_max_diff_ms", "blocking_diff_ms")}
                          | {"s": r["_t"], "parse_ms": (r.get("detail") or {}).get("parse_ms")}
                          for r in dev.find(lambda r: r.get("event") == "update")]
        rec["dir_saved"] = [{"s": r["_t"], "floor_ok": r.get("floor_ok"), "va": (r.get("saved") or {}).get("newest_va")}
                            for r in dev.find(lambda r: r.get("event") == "dir_saved")]
        rec["links"] = [{"s": r["_t"], "up": r.get("up")} for r in dev.find(lambda r: r.get("event") == "link")]
        rec["eth"] = [{"s": r["_t"], "event": r["event"], "up": r.get("up")}
                      for r in dev.find(lambda r: r.get("event") in ("eth_link", "eth_ip"))]
        rec["mem_rows"] = [{k: r.get(k) for k in ("tag", "s", "internal", "psram", "idle", "tor_heap", "contacts", "tor_state",
                                                  "time_validity", "time_source", "alloc_fail", "_t")}
                           for r in dev.find(lambda r: r.get("event") == "mem")]
        rec["start_connects"] = next(iter(dev.find(lambda r: r.get("event") == "start_connects")[-1:]), None)
        summ = next(iter(dev.find(lambda r: r.get("event") == "start_summary")[-1:]), None)
        if summ:
            rec["start_rows"] = summ.get("rows")
        rec["clock_err"] = clock_rows(dev)
        rec["netcount"] = [r for r in dev.find(lambda r: r.get("event") == "netcount")]
        rec["status_rows"] = [{"s": r["_t"], "p": r.get("p"), "text": r.get("text")}
                              for r in dev.find(lambda r: r.get("event") in ("status", "boot_status"))]
        rec["tor_errors"] = [{"s": r["_t"], "event": r["event"], "kind": r.get("kind"), "rc": r.get("rc"), "reason": r.get("reason")}
                             for r in dev.find(lambda r: r.get("event") in ("arti_error", "stream_blocked", "tor_failed", "clock_not_set"))]
        rec["core_logs"] = {k: [r["v"] for r in dev.find(lambda r, k=k: r.get("event") == k)] for k, _ in LOGS}
        rec["deliveries"] = [{"c": r.get("c"), "st": r.get("st"), "seq": r.get("seq")} for r in dev.find(lambda r: r.get("event") == "delivery")]
        rec["msgs_in"] = [{"c": r.get("c")} for r in dev.find(lambda r: r.get("event") == "msg" and not r.get("out"))]
        rec["cli_drops"] = {cli.name: cli.drops for cli in clis}
        rec["exit"] = exit_summary(dev, 0.0)
        for cli in clis:
            await cli.close()
        if tor:
            tor.terminate()
            try:
                tor.wait(30)
            except subprocess.TimeoutExpired:
                tor.kill()
        dev.stop = True
        await asyncio.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()


def run(root, label, name, run_label):
    global ASK
    require(read(root / "installed.json")["matched"] == label, "image not installed")
    folder = root / "runs" / run_label
    folder.mkdir(parents=True)
    ASK = folder / "ask.txt"
    relays = read(OPTS["relays"]) if OPTS.get("relays") else read(root / "relays.json")
    rec = asyncio.run(scenario(root, label, name, run_label, folder, relays))
    rec["uart_sha256"] = sha((folder / "device.uart").read_bytes())
    rec["opts"] = {k: v for k, v in OPTS.items() if k != "relays"}
    save(folder / "receipt.json", rec)
    show = {k: rec.get(k) for k in ("label", "attempt", "tor_ready_s", "clock_set", "clock_ready", "once", "error", "panic",
                                     "unexplained_restart", "seconds", "c1_first_message_in_s", "c1_first_message_out_s")}
    show["messages_ok"] = sum(1 for m in rec["messages"] if m.get("ok"))
    show["messages"] = len(rec["messages"])
    print(json.dumps(show))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root", type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("backup"); s.add_argument("--tag")
    s = sub.add_parser("stage"); s.add_argument("label"); s.add_argument("build")
    s = sub.add_parser("install"); s.add_argument("label")
    s = sub.add_parser("erase"); s.add_argument("--state", action="store_true"); s.add_argument("--dir", action="store_true")
    # #113: an older stored directory from the private lab area back into tor_dir (nothing else).
    s = sub.add_parser("dirrestore"); s.add_argument("source", type=Path)
    s = sub.add_parser("run"); s.add_argument("label"); s.add_argument("scenario", choices=sorted(MINUTES))
    s.add_argument("run_label")
    s.add_argument("--relays", type=Path, help="#095: relays file (field onion: uri_board, uri_cli)")
    s.add_argument("--pair", default="F,G", help="#095: contact keys of the onion pair")
    s.add_argument("--hours", type=float, default=4.0)
    s.add_argument("--loss-min", type=float, default=100.0)
    s.add_argument("--attach", action="store_true", help="#102: a soak on the running board (no reset, no bootstrap)")
    s.add_argument("--at", default="", help="#102: console lines at soak minutes, e.g. 4:torupdate,14:torupdatefull")
    a = p.parse_args()
    if a.cmd == "backup":
        # The reset after the read boots the installed headless image: a bootstrap.
        reserve(a.root, f"backup-{a.tag or 'before-092'}-boot")
        board(a.root, "backup", *(["--tag", a.tag] if a.tag else []))
    elif a.cmd == "stage":
        stage(a.root, a.label, a.build)
    elif a.cmd == "install":
        # The headless image boots and starts Tor after the install's reset: a bootstrap.
        reserve(a.root, f"install-{a.label}-boot")
        board(a.root, "install", "--candidate", a.root / "matched" / a.label)
        save(a.root / "installed.json", {"matched": a.label})
    elif a.cmd == "erase":
        flags = [f for f, on in (("--state", a.state), ("--dir", a.dir)) if on]
        require(flags, "erase needs a flag")
        reserve(a.root, "erase-boot")
        board(a.root, "erase", *flags)
    elif a.cmd == "dirrestore":
        reserve(a.root, f"dirrestore-{a.source.stem}-boot")
        board(a.root, "dirrestore", "--from", a.source)
    else:
        at = [(float(m), line) for m, _, line in (x.partition(":") for x in a.at.split(",") if x)]
        OPTS.update(pair=tuple(a.pair.split(",")), hours=a.hours, loss_min=a.loss_min, relays=a.relays, at=at, attach=a.attach)
        rec_opts = {k: (str(v) if isinstance(v, Path) else v) for k, v in OPTS.items() if k != "relays"}
        print(json.dumps({"opts": rec_opts}), flush=True)
        run(a.root, a.label, a.scenario, a.run_label)


if __name__ == "__main__":
    main()
