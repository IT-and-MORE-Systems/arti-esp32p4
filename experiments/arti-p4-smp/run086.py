"""#086 COM8 runner (LAB ONLY): the SimpleGo core over Tor against a SimpleX CLI.

  stage LABEL BUILD           copy a built image into PRIVATE/matched/LABEL
  install LABEL               write table and app (board086.py; nvs_keep and phy_init checked)
  erase [--core-nvs] [--state] [--dir]
  run LABEL SCENARIO RUN      hard reset, provision, drive board and CLI, capture

Scenarios
  d1     fresh core NVS: the board invites, CLI A (direct, the DNS relay) joins,
         messages both ways with receipts; then D3 (the board joins an
         invitation of CLI B on a second relay, messages both ways, circuits
         per relay) and D4 (netcount, Tor connect targets)
  d5     warm restart: contacts of d1 reconnect, messages both ways on both
  d6     60 min soak: a message every 5 min both ways (contacts alternate),
         one local WLAN loss, directory updates counted
  d2     fresh core NVS, onion image: as D1 with CLI C, which reaches the
         onion relay through the official Tor's SOCKS port (client only)

Limits as in #084: at most 30 board bootstraps, 60 s apart; the attempt
ledger is PRIVATE/attempts.json. The private folder holds UART captures, CLI
databases and logs, invitation links and message texts; none of it is
published. The receipt of a run (PRIVATE/runs/RUN/receipt.json) holds
numbers and hashes only and is the input of summarize086.py.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import statistics
import struct
import subprocess
import sys
import threading
import time
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from board086 import ELF, FILES, layout  # noqa: E402

LIMIT = 30
CLI_EXE = "D:/SimpleGo/tools/simplex-chat-7.1.5/simplex-chat.exe"
HOST_SMP = "D:/t82/target-host2/release/host-smp.exe"
# D2's CLI: Tor Expert Bundle 16.0.4 for Windows, signature checked, client only.
TOR_EXE = "D:/t86/torbundle/bundle/tor/tor.exe"
TORRC = "D:/t86/torbundle/torrc"
TOR_SOCKS = 9056
COPY = list(FILES.values()) + ["flasher_args.json", ELF, "sg_tor_device.map", "config/sdkconfig.json"]
MINUTES = {"d1": 60, "d5": 30, "d6": 80, "d2": 60}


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


def config(root):
    cfg = read(root / "app.json")
    require(sha(Path(cfg["credentials"]).read_bytes()) == cfg["credentials_sha256"], "credential file changed")
    return cfg


def board(root, cfg, step, *options):
    cmd = [sys.executable, "-B", str(HERE / "board086.py"), step, str(root),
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
    ids = {"app_sha256": sha((dest / FILES["0x10000"]).read_bytes()), "elf_sha256": sha((dest / ELF).read_bytes()),
           "app_bytes": (dest / FILES["0x10000"]).stat().st_size}
    save(dest / "identity.json", ids)
    print(json.dumps(ids))


def install(root, label):
    board(root, config(root), "install", "--candidate", root / "matched" / label)
    save(root / "installed.json", {"matched": label})


def reserve(root, label):
    p = root / "attempts.json"
    data = read(p) if p.exists() else {"board": []}
    require(len(data["board"]) < LIMIT, "board bootstrap budget exhausted")
    if data["board"]:
        require(time.time() - data["board"][-1]["t"] >= 60, "backoff between board attempts")
    data["board"].append({"t": time.time(), "label": label})
    save(p, data)
    return len(data["board"])


def frame(credentials):
    cfg = json.loads(Path(credentials).read_bytes())
    ssid, password = cfg["ssid"].encode(), cfg["password"].encode()
    require(1 <= len(ssid) <= 32 and len(password) <= 64 and b"\0" not in ssid + password, "private input length")
    data = bytearray(struct.pack("<4sBB32s64s58sqB", b"SG52", len(ssid), len(password), ssid, password,
                                 bytes(58), time.time_ns() // 1000000, 0))
    data.extend(struct.pack("<I", zlib.crc32(data)))
    return data


def token():
    return "t086-" + os.urandom(6).hex()


class Device:
    """COM8: lines in a reader thread, rows parsed; console lines written."""

    def __init__(self, folder, ids):
        import serial
        self.serial = serial
        self.ids = ids
        self.out = (folder / "device.uart").open("xb", buffering=0)
        self.rows, self.links, self.netcount = [], [], []
        self.lock = threading.Lock()
        self.start = time.monotonic()
        self.boots, self.panic, self.unexplained = [], False, None
        self.sent = False
        self.seen_seq = set()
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

    def write(self, line):
        data = (line + "\n").encode()
        for i in range(0, len(data), 64):
            self.port.write(data[i:i + 64])
            time.sleep(0.01)

    def reader(self):
        buf = bytearray()
        while not self.stop:
            try:
                chunk = self.port.read(self.port.in_waiting or 1)
            except (self.serial.SerialException, OSError):
                time.sleep(1)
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
            if self.sent and not getattr(self, "expect_reboot", False):
                self.unexplained = {"s": round(t, 3)}
            self.boot_ok = row["elf_sha256"] == self.ids["elf_sha256"]
        if line == "SG52 INPUT" and self.on_input:
            self.on_input()
        if "Guru Meditation" in line or "abort() was called" in line:
            self.panic = True
        m = re.search(r"NETCOUNT: TEST: in (\d+) s: tcp_connect (\d+), udp_sendto (\d+), getaddrinfo (\d+), "
                      r"dns_gethostbyname (\d+)", line)
        if m:
            with self.lock:
                self.netcount.append(dict(zip(("s", "tcp_connect", "udp_sendto", "getaddrinfo", "dns"),
                                              map(int, m.groups()))))
        for prefix in ("SG86 ", "SG82 ", "SG27 "):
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
        if line.startswith("SG86 LINK ") or line.startswith("SG86 LINKFULL "):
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
    """A SimpleX CLI (simplex-chat -p) driven through its WebSocket API."""

    def __init__(self, name, folder, port, servers, socks=None):
        self.name, self.port = name, port
        self.events, self.corr = [], 0
        folder.mkdir(parents=True, exist_ok=True)
        args = [CLI_EXE, "-d", str(folder / "db"), "--user-display-name", name, "-p", str(port), "-y",
                "--tcp-timeout", "45"]
        # The servers are stored in the profile: passing -s again on a restart makes the CLI
        # insert them a second time and stop on a UNIQUE constraint (#086 d5-r1).
        if not (folder / "db_chat.db").exists():
            args += ["-s", servers]
        if socks:
            args += ["--socks-proxy", f"127.0.0.1:{socks}", "--socks-mode", "onion"]
        self.args = args
        self.log = (folder / "cli.log").open("ab")
        self.ws = None
        self.replies = {}
        # Lost API connections, with the CLI's exit code if it ended (#086 d6-r1).
        self.drops = []
        self.spawn()

    def spawn(self):
        # Own process group: console signals for the runner do not reach the CLI.
        self.proc = subprocess.Popen([a for a in self.args], stdin=subprocess.DEVNULL, stdout=self.log,
                                     stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        if "-s" in self.args:
            i = self.args.index("-s")
            del self.args[i:i + 2]

    async def revive(self):
        """Reconnect after a lost API connection; restart the CLI if it ended."""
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
        self.corr += 1
        cid = str(self.corr)
        import websockets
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
    """(contactId, text) of received messages in a newChatItems event."""
    out = []
    for it in resp.get("chatItems", []):
        ci, info = it.get("chatItem", {}), it.get("chatInfo", {})
        c = ci.get("content", {})
        if c.get("type") == "rcvMsgContent":
            out.append((info.get("contact", {}).get("contactId"), c.get("msgContent", {}).get("text")))
    return out


def rcvd_in(resp):
    """Texts of our sent items the peer confirmed (sndRcvd)."""
    out = []
    for it in resp.get("chatItems", []):
        ci = it.get("chatItem", {})
        if ci.get("meta", {}).get("itemStatus", {}).get("type") == "sndRcvd":
            out.append(ci.get("content", {}).get("msgContent", {}).get("text"))
    return out


async def exchange(dev, cli, slot, contact_id, rec, tag, receipts_wait=120):
    """One message each way on (device slot, CLI contact). Times in ms."""
    row = {"tag": tag, "slot": slot}
    # Device to CLI
    text = token()
    t0 = time.monotonic()
    s0 = dev.now()
    dev.write(f"msg {slot} {text}")
    # The core reports our own message by its sequence number only (delivery rows).
    first = await dev.wait(lambda r: r.get("event") == "delivery" and r.get("c") == slot
                           and r.get("seq") not in dev.seen_seq, 300, s0)
    seq = first["seq"] if first else None
    if seq is not None:
        dev.seen_seq.add(seq)
    got = await cli.wait("newChatItems", lambda r: any(t == text for _, t in texts_in(r)), 300, t0)
    row["d2c_ms"] = round((got["_t"] - t0) * 1000) if got else None
    if seq is not None:
        rc = await dev.wait(lambda r: r.get("event") == "delivery" and r.get("seq") == seq and r.get("st") == 2,
                            receipts_wait, s0)
        row["d2c_receipt_ms"] = round((rc["_t"] - s0) * 1000) if rc else None
    # CLI to device
    text2 = token()
    t1 = time.monotonic()
    s1 = dev.now()
    body = json.dumps([{"msgContent": {"type": "text", "text": text2}}])
    await cli.cmd(f"/_send @{contact_id} json {body}", 60)
    inn = await dev.wait(lambda r: r.get("event") == "msg" and not r.get("out") and r.get("h") == fnv64(text2), 300, s1)
    row["c2d_ms"] = round((inn["_t"] - s1) * 1000) if inn else None
    rr = await cli.wait("chatItemsStatusesUpdated", lambda r: text2 in rcvd_in(r), receipts_wait, t1)
    row["c2d_receipt_ms"] = round((rr["_t"] - t1) * 1000) if rr else None
    row["ok"] = all(row.get(k) is not None for k in ("d2c_ms", "c2d_ms"))
    rec["messages"].append(row)
    rec.setdefault("_sent", []).extend([("d2c", fnv64(text)), ("c2d", fnv64(text2))])
    print(json.dumps({k: v for k, v in row.items()}), flush=True)
    return row


def stream_summary(dev, since=0.0):
    rows = dev.find(lambda r: r.get("event") == "stream_open", since)
    ok = [r for r in rows if r.get("rc") == 0]
    by_relay = {}
    for r in ok:
        by_relay.setdefault(r.get("relay"), set()).add(r.get("circ"))
    return {"opens": len(rows), "ok": len(ok), "failed": len(rows) - len(ok),
            "fail_by_rc": {str(c): sum(1 for r in rows if r.get("rc") == c) for c in {r.get("rc") for r in rows} if c != 0},
            "relays": len(by_relay), "circuits_per_relay": {k: len(v) for k, v in by_relay.items()},
            "relays_share_circuit": any(a != b and by_relay[a] & by_relay[b] - {None}
                                        for a in by_relay for b in by_relay)}


async def boot(dev, root, run_label, rec):
    """Hard reset, check the image, provision. Time zero is the record."""
    def send():
        if dev.sent:
            return
        rec["attempt"] = reserve(root, run_label)
        data = frame(config(root)["credentials"])
        try:
            dev.port.write(data)
        finally:
            data[:] = bytes(len(data))
        dev.sent = True
        rec["sent_s"] = round(dev.now(), 3)
    dev.on_input = send
    dev.reset()
    end = time.monotonic() + 90
    while not dev.sent and time.monotonic() < end:
        await asyncio.sleep(0.2)
    require(dev.sent and getattr(dev, "boot_ok", False), "boot or provisioning")
    t0 = rec["sent_s"]
    ready = await dev.wait(lambda r: r.get("event") == "tor_ready", 20 * 60, t0)
    rec["tor_ready_s"] = round(ready["_t"] - t0, 1) if ready else None
    rec["bootstrap_ms"] = ready.get("bootstrap_ms") if ready else None
    first = await dev.wait(lambda r: r.get("event") == "stream_open" and r.get("rc") == 0, 10 * 60, t0)
    rec["first_relay_s"] = round(first["_t"] - t0, 1) if first else None
    return first is not None


async def scenario(root, label, name, run_label, folder, relays):
    ids = read(root / "matched" / label / "identity.json")
    dev = Device(folder, ids)
    threading.Thread(target=dev.reader, daemon=True).start()
    rec = {"label": run_label, "image": label, "scenario": name, "elf_sha256": ids["elf_sha256"], "messages": []}
    clis, host = [], None
    deadline = time.monotonic() + MINUTES[name] * 60
    cli_root = root / "cli"
    try:
        # D2: the board reaches the relay by its onion address, and its invitation names
        # only that address (the core keeps one host per relay), so CLI C must reach the
        # onion too. d2-r1 tried the CLI direct by the DNS name (it could not join);
        # d2-r2 used the PC twin's SOCKS port (SG86_D2_TWIN=1). Since #086 addendum 2 the
        # CLI uses the official Tor Expert Bundle (client only, SOCKS on 127.0.0.1).
        d2_socks = name == "d2"
        twin = os.environ.get("SG86_D2_TWIN") == "1"
        rec["d2_cli_path"] = ("twin_socks_onion" if twin else "tor_socks_onion") if d2_socks else None
        socks_port = 9086 if twin else TOR_SOCKS
        if d2_socks:
            host_log = (folder / ("host-smp.log" if twin else "tor.log")).open("wb")
            if twin:
                host = subprocess.Popen([HOST_SMP, "D:/t86/pc-socks", str(root / "relays.json"), "socks=9086", "hold=120"],
                                        stdout=host_log, stderr=subprocess.STDOUT)
                ready = b"socks_listening"
            else:
                host = subprocess.Popen([TOR_EXE, "-f", TORRC, "Log", "notice stdout"],
                                        stdout=host_log, stderr=subprocess.STDOUT)
                ready = b"Bootstrapped 100%"
            for _ in range(600):
                if ready in Path(host_log.name).read_bytes():
                    break
                await asyncio.sleep(1)
            require(ready in Path(host_log.name).read_bytes(), "PC SOCKS proxy")
        if not await boot(dev, root, run_label, rec):
            rec["error"] = "no relay connection"
            return rec
        t0 = rec["sent_s"]
        if name in ("d1", "d2"):
            # D1/D2: the board invites, the CLI joins.
            await asyncio.sleep(15)
            cli = Cli("labA" if name == "d1" else "labC", cli_root / ("A" if name == "d1" else "C"),
                      5301 if name == "d1" else 5303,
                      relays["dns"]["uri"] if name == "d1" else relays["onion"]["uri_cli"],
                      socks=socks_port if d2_socks else None)
            clis.append(cli)
            await cli.connect()
            s = dev.now()
            dev.write("invite")
            short, full = await dev.wait_link(s, 300)
            rec["invite_s"] = round(dev.now() - s, 1) if short else None
            require(short, "no invitation from the board")
            tj = time.monotonic()
            # Up to three joins: the PC twin's first onion descriptor fetch can fail
            # (its learned circuit build timeout); the board is not involved in that.
            rec["cli_join_resp"] = []
            for link in [short, full or short, full or short]:
                resp = await cli.cmd(f"/c {link}", 300)
                rec["cli_join_resp"].append((resp or {}).get("type"))
                if rec["cli_join_resp"][-1] in ("sentConfirmation", "sentInvitation"):
                    break
                await asyncio.sleep(20)
            done = await dev.wait(lambda r: r.get("event") == "connect_done", 600, s)
            cc = await cli.wait("contactConnected", lambda r: True, 120, tj)
            rec["contact1"] = {"device_slot": done.get("c") if done else None, "pq": done.get("pq") if done else None,
                               "connect_s": round(done["_t"] - s, 1) if done else None, "cli_connected": cc is not None}
            if not (done and cc):
                rec["error"] = "contact 1 not connected"
                return rec
            cid = cc["resp"]["contact"]["contactId"]
            save(cli_root / (cli.name + ".json"), {"contactId": cid, "slot": done["c"]})
            for i in range(3):
                await exchange(dev, cli, done["c"], cid, rec, f"{name}-{i}")
            if name == "d1":
                # D3: the board joins CLI B's invitation on the second relay.
                cli_b = Cli("labB", cli_root / "B", 5302, relays["onion"]["uri_cli"])
                clis.append(cli_b)
                await cli_b.connect()
                inv = await cli_b.cmd("/c", 300) or {}
                link = (inv.get("connLinkInvitation") or {})
                link = link.get("connShortLink") or link.get("connFullLink")
                require(link, "CLI B invitation")
                tb = time.monotonic()
                s = dev.now()
                dev.write(f"link {link}")
                pv = await dev.wait(lambda r: r.get("event") in ("link_preview", "link_error"), 300, s)
                rec["d3_preview"] = pv.get("event") if pv else None
                dev.write("join")
                done2 = await dev.wait(lambda r: r.get("event") == "connect_done" and r.get("c") != done["c"], 600, s)
                cc2 = await cli_b.wait("contactConnected", lambda r: True, 300, tb)
                rec["contact2"] = {"device_slot": done2.get("c") if done2 else None,
                                   "connect_s": round(done2["_t"] - s, 1) if done2 else None, "cli_connected": cc2 is not None}
                if done2 and cc2:
                    cid2 = cc2["resp"]["contact"]["contactId"]
                    save(cli_root / "labB.json", {"contactId": cid2, "slot": done2["c"]})
                    for i in range(2):
                        await exchange(dev, cli_b, done2["c"], cid2, rec, f"d3-{i}")
                rec["streams"] = stream_summary(dev, t0)
                # D4: counts at lwIP and Tor's connect targets.
                dev.write("netcount")
                dev.write("torcheck")
                await asyncio.sleep(5)
                rec["d4"] = {"netcount": dev.netcount[-1] if dev.netcount else None,
                             "targets": next(iter(dev.find(lambda r: r.get("event") == "d4_targets")[-1:]), None)}
        elif name in ("d5", "d6"):
            a = read(cli_root / "labA.json")
            b = read(cli_root / "labB.json") if (cli_root / "labB.json").exists() else None
            cli_a = Cli("labA", cli_root / "A", 5301, relays["dns"]["uri"])
            clis.append(cli_a)
            await cli_a.connect()
            pairs = [(cli_a, a)]
            if b:
                cli_b = Cli("labB", cli_root / "B", 5302, relays["onion"]["uri_cli"])
                clis.append(cli_b)
                await cli_b.connect()
                pairs.append((cli_b, b))
            await asyncio.sleep(20)
            dev.write("contacts")
            await asyncio.sleep(2)
            rec["contacts"] = next(iter(dev.find(lambda r: r.get("event") == "contacts")[-1:]), None)
            if name == "d5":
                for cli, c in pairs:
                    await exchange(dev, cli, c["slot"], c["contactId"], rec, f"d5-{cli.name}")
            else:
                start = time.monotonic()
                k = 0
                lost = False
                while time.monotonic() - start < 60 * 60:
                    cli, c = pairs[k % len(pairs)]
                    for x, _ in pairs:
                        await x.alive()
                    await exchange(dev, cli, c["slot"], c["contactId"], rec, f"d6-{k}")
                    k += 1
                    nxt = start + k * 5 * 60
                    if not lost and time.monotonic() - start > 25 * 60:
                        # Between two messages: the next one goes out at least 90 s after
                        # the loss (d6-r2 sent one 2 s after it, which the core marks failed).
                        dev.write("loss")
                        rec["loss_s"] = round(dev.now() - t0, 1)
                        lost = True
                        nxt = max(nxt, time.monotonic() + 90)
                    while time.monotonic() < nxt and time.monotonic() < deadline:
                        await asyncio.sleep(1)
            dev.write("netcount")
            dev.write("torcheck")
            await asyncio.sleep(5)
            rec["d4"] = {"netcount": dev.netcount[-1] if dev.netcount else None,
                         "targets": next(iter(dev.find(lambda r: r.get("event") == "d4_targets")[-1:]), None)}
            rec["streams"] = stream_summary(dev, t0)
        # Message counts: every message once.
        recv_dev = [r["h"] for r in dev.find(lambda r: r.get("event") == "msg" and not r.get("out"))]
        sent = rec.pop("_sent", [])
        rec["once"] = {"c2d_sent": sum(1 for d, _ in sent if d == "c2d"),
                       "c2d_arrived_once": sum(1 for d, h in sent if d == "c2d" and recv_dev.count(h) == 1),
                       "c2d_duplicates": sum(1 for d, h in sent if d == "c2d" and recv_dev.count(h) > 1)}
        texts = [t for cli in clis for e in cli.find("newChatItems") for _, t in texts_in(e["resp"])]
        hashes = [fnv64(t) for t in texts if t]
        rec["once"].update({"d2c_sent": sum(1 for d, _ in sent if d == "d2c"),
                            "d2c_arrived_once": sum(1 for d, h in sent if d == "d2c" and hashes.count(h) == 1),
                            "d2c_duplicates": sum(1 for d, h in sent if d == "d2c" and hashes.count(h) > 1)})
        dev.write("mem")
        dev.write("report")
        await asyncio.sleep(3)
        return rec
    finally:
        rec.setdefault("_sent", None)
        rec.pop("_sent", None)
        rec["panic"] = dev.panic
        rec["unexplained_restart"] = dev.unexplained
        rec["boots"] = dev.boots
        rec["seconds"] = round(dev.now(), 1)
        rec["updates"] = len(dev.find(lambda r: r.get("event") == "update"))
        rec["dir_saved"] = len(dev.find(lambda r: r.get("event") == "dir_saved"))
        rec["links"] = [r for r in dev.find(lambda r: r.get("event") == "link")]
        rec["mem_rows"] = [{k: r.get(k) for k in ("tag", "s", "internal", "psram", "idle_wifi", "tor_heap", "contacts", "_t")}
                           for r in dev.find(lambda r: r.get("event") == "mem")]
        rec["res_rows"] = [{"event": r.get("event"), "_t": r["_t"], "res": r.get("res")}
                           for r in dev.find(lambda r: isinstance(r.get("res"), dict))]
        rec["cli_drops"] = {cli.name: cli.drops for cli in clis}
        for cli in clis:
            await cli.close()
        if host:
            host.terminate()
            try:
                host.wait(30)
            except subprocess.TimeoutExpired:
                host.kill()
        dev.stop = True
        await asyncio.sleep(0.3)
        dev.port.close()
        dev.out.close()


def run(root, label, name, run_label):
    require(read(root / "installed.json")["matched"] == label, "image not installed")
    folder = root / "runs" / run_label
    folder.mkdir(parents=True)
    relays = read(root / "relays.json")
    rec = asyncio.run(scenario(root, label, name, run_label, folder, relays))
    rec["uart_sha256"] = sha((folder / "device.uart").read_bytes())
    save(folder / "receipt.json", rec)
    show = {k: rec.get(k) for k in ("label", "attempt", "first_relay_s", "tor_ready_s", "contact1", "contact2",
                                     "once", "error", "panic", "unexplained_restart", "updates", "seconds")}
    show["messages_ok"] = sum(1 for m in rec["messages"] if m.get("ok"))
    show["messages"] = len(rec["messages"])
    print(json.dumps(show))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root", type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage"); s.add_argument("label"); s.add_argument("build")
    s = sub.add_parser("install"); s.add_argument("label")
    s = sub.add_parser("erase")
    s.add_argument("--core-nvs", action="store_true"); s.add_argument("--state", action="store_true")
    s.add_argument("--dir", action="store_true")
    s = sub.add_parser("run"); s.add_argument("label"); s.add_argument("scenario", choices=sorted(MINUTES))
    s.add_argument("run_label")
    a = p.parse_args()
    if a.cmd == "stage":
        stage(a.root, a.label, a.build)
    elif a.cmd == "install":
        install(a.root, a.label)
    elif a.cmd == "erase":
        flags = [f for f, on in (("--core-nvs", a.core_nvs), ("--state", a.state), ("--dir", a.dir)) if on]
        require(flags, "erase needs a flag")
        board(a.root, config(a.root), "erase", *flags)
    else:
        run(a.root, a.label, a.scenario, a.run_label)


if __name__ == "__main__":
    main()
