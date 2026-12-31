"""#174 (LAB ONLY): the long run on image r172e, by itself. Host script only; the plan and the words are in docs/engineering/174-definition.md.
Console words and the cold start are series172.py's (`sdformat16`, `torgo`, `torarenastop`, `dispload`), the identity check is board092.py's, the
judgement is sum174.py's. New here: every command is acknowledged by a row before the next one, a state file, one line per case at once.

  python -B soak174.py PRIVATE --install                 identity check, r172e with --hold (no start)
  python -B soak174.py PRIVATE --blocks N                N blocks, then Tor stopped and wiped
  python -B soak174.py PRIVATE --until 2026-12-26T08:00  blocks until that time: the case that runs is finished, then Tor stopped and wiped, the summary
  python -B soak174.py --selftest                        the parts without a board

PRIVATE: app.json (identity_log), matched/, protected-before.bin, exits172.json ({o}: a public relay's onion host, put in as the line is sent; no
log line has it). Written there: state.json, cases.jsonl (where a case is in the log), results.jsonl (its verdict), soak.log, runs/RUN/device.uart and
runs/RUN/times.tsv (byte offset and PC time, every 0.25 s). Only COM8 is opened, and only if its USB bridge is the one of the identity check."""
import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sum174  # noqa: E402

LABEL, APP = "r172e", "cd7014b07d261de164c445cbfb11fd79cc6777b5a13914514439e0c64b0d1c52"
PORT = "COM8"
COLD_HOUR, COLD_ALL, COLD_GAP_S = 4, 90, 600   # the gap spreads them over the hour
READY_S, SAVE_S, OPEN_S = 600, 1200, 300
WIPE_AGAIN_S = 3
READY = rb'"event":"tor_ready"|"phase":"relay_connect"|"event":"start_work_released"'
E = lambda *names: b"|".join(b'"event":"%s"' % n.encode() for n in names)
# The row that proves a command was taken, and how long it may take.
ACK = [
    ("torstart", E("torstart", "tor_start"), 60), ("torarenastop", E("tor_stopping", "arena_stop", "tor_stopped", "arena_restart"), 60),
    ("torcancelat", E("cancel_asked", "cancel_returned", "tor_stopping", "memory_back"), 60), ("torwipe", E("region_wipe", "region_left"), 60), ("torstopped", E("stopped_now"), 30),
    ("sdformat16", E("sdformat", "sdformat_mount"), 120), ("dispload on", rb'"event":"dispload","on":true', 30), ("dispload off", rb'"event":"dispload","on":false', 30),
    ("cpusample on", rb'"event":"cpusample","on":true', 30), ("cpusample off", rb'"event":"cpusample","on":false', 30), ("torupdate", E("dir_update_asked"), 60),
    ("torprof", rb'"tag":"asked"', 60), ("torstatus", E("torstatus"), 30), ("torarena", rb'"tag":"ask"', 30), ("mem", rb'"tag":"asked"', 30),
    ("torphone", E("cold_dir_restart", "reset_reason", "boot"), 40), ("torgo", E("torgo"), 30), ("xclose", E("xlist"), 30), ("xlist", E("xlist"), 30),
    ("xopen 0", rb'"event":"xopen(?:_refused)?","slot":0', 80), ("xopen 1", rb'"event":"xopen(?:_refused)?","slot":1', 80), ("xopen 2", rb'"event":"xopen(?:_refused)?","slot":2', 80),
    ("clock", rb'"event":"clock","tag":"asked"', 60),
]


class Bad(Exception):
    """This case cannot be counted: a fault of the tool, the cable or the PC."""


class Lost(Bad):
    """The serial port is gone."""


class Reset(Exception):
    """The board booted or panicked without being asked."""


class End(Exception):
    """The run is over (reason)."""


def ack_of(line):
    for name, rx, s in ACK:
        if line.startswith(name):
            return re.compile(rx), s
    raise KeyError(line.split()[0])


def utc():
    return time.time()


def bridge():
    """COM8's USB bridge as a hash (its serial number stays out of every file)."""
    from serial.tools import list_ports
    for p in list_ports.comports():
        if p.device == PORT:
            return hashlib.sha256(f"{p.vid}:{p.pid}:{p.serial_number}".encode()).hexdigest()
    return None


class Port:
    """COM8 and its log: a reader thread writes every byte to the disk at once and keeps it for the waits."""

    def __init__(self, folder, want):
        import serial
        folder.mkdir(parents=True)
        self.serial, self.want = serial, want
        self.out = (folder / "device.uart").open("xb", buffering=0)
        self.times = (folder / "times.tsv").open("x", buffering=1)
        self.buf, self.lost, self.stop, self.p = bytearray(), False, False, None
        self.lock = threading.Lock()
        self.open()
        threading.Thread(target=self.reader, daemon=True).start()

    def open(self):
        if bridge() != self.want:
            raise End("COM8 is not the bridge of the identity check: nothing was sent")
        p = self.serial.Serial(port=None, baudrate=115200, timeout=0.05)
        p.dtr = p.rts = False
        p.port = PORT
        p.open()
        self.p, self.lost = p, False

    def close(self):
        p, self.p = self.p, None
        if p:
            try:
                p.close()
            except Exception:  # noqa: BLE001 - a port that is gone
                pass

    def reader(self):
        last = 0.0
        while not self.stop:
            p = self.p
            if p is None or self.lost:
                time.sleep(0.1)
                continue
            try:
                chunk = p.read(p.in_waiting or 1)
            except Exception:  # noqa: BLE001 - the port vanished
                if self.p is p:
                    self.lost = True
                continue
            if chunk:
                with self.lock:
                    at = len(self.buf)
                    self.buf += chunk
                self.out.write(chunk)
                if time.time() - last >= 0.25:
                    last = time.time()
                    self.times.write(f"{at}\t{last:.2f}\n")

    def size(self):
        with self.lock:
            return len(self.buf)

    def part(self, a, b=None):
        with self.lock:
            return bytes(self.buf[a:b])

    def write(self, line):
        if self.lost or self.p is None:
            raise Lost("the serial port is gone")
        data = (line + "\n").encode()
        try:
            for i in range(0, len(data), 64):
                self.p.write(data[i:i + 64])
                time.sleep(0.01)
        except Exception as e:  # noqa: BLE001
            self.lost = True
            raise Lost("the serial port is gone") from e

    def en_pulse(self):
        self.p.dtr = False
        self.p.rts = True
        time.sleep(0.2)
        self.p.rts = False


class Run:
    def __init__(self, root, until, blocks):
        self.root, self.until, self.max_blocks = root, until, blocks
        self.st = {"case": 0, "block": 0, "cold": [], "full": [], "panics": 0, "pauses": 0, "misses": 0, "phase": "begin", "counts": {}, "bridge": None, "run": None}
        f = root / "state.json"
        if f.exists():
            self.st.update(json.loads(f.read_text()))
        self.names = json.loads((root / "exits172.json").read_text())
        self.port, self.mark, self.meta = None, 0, None
        self.running, self.load, self.va, self.before = False, False, None, None
        self.booting, self.boot_seen, self.fresh = False, 0, False
        self.log_f = (root / "soak.log").open("a", buffering=1, encoding="utf-8")

    # ---- files
    def log(self, text):
        self.log_f.write(f"{dt.datetime.now():%m-%d %H:%M:%S} {text}\n")

    def save(self, phase=None):
        if phase:
            self.st["phase"] = phase
        self.st.update(at=f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}", pid=os.getpid(), load=self.load, tor_running=self.running)
        t = self.root / "state.tmp"
        t.write_text(json.dumps(self.st, indent=1))
        for _ in range(20):
            try:
                os.replace(t, self.root / "state.json")
                return
            except PermissionError:   # someone reads it
                time.sleep(0.1)

    # ---- the board
    def watch(self):
        """A panic or a boot nobody asked for, and the port."""
        if self.port.lost:
            raise Lost("the serial port is gone")
        new = self.port.part(self.boot_seen)
        if len(new) < 40:
            return
        self.boot_seen += len(new) - 40
        if self.booting:
            return
        t = new.decode("latin1")
        if sum174.PANIC.search(t) or 'SG27 {"event":"boot"' in t or '"event":"reset_reason"' in t:
            raise Reset("panic or unexpected boot")

    def wait(self, rx, timeout, since):
        """A row since `since`; every 10 s also among the rows that another task's print cut."""
        rx = rx if hasattr(rx, "search") else re.compile(rx)
        end, look = time.monotonic() + timeout, time.monotonic() + 10
        while True:
            self.watch()
            data = self.port.part(since)
            if rx.search(data):
                return True
            now = time.monotonic()
            if now >= look or now >= end:
                look = now + 10
                if any(rx.search(json.dumps(r, separators=(",", ":")).encode()) for _, r in sum174.rows(data.decode("latin1"))):
                    return True
            if now >= end:
                return False
            time.sleep(0.25)

    def nap(self, s):
        end = time.monotonic() + s
        while time.monotonic() < end:
            self.watch()
            time.sleep(min(0.5, max(0, end - time.monotonic())))

    def send(self, line):
        """One command and its acknowledgement; without it the case is invalid and the queue is cleared."""
        rx, s = ack_of(line)
        at = self.port.size()
        self.port.write("")
        time.sleep(0.3)
        out = line
        for k, v in self.names.items():
            out = out.replace("{" + k + "}", v)
        self.port.write(out)
        if not self.wait(rx, s, at):
            self.log(f"NOT ACKNOWLEDGED: {line} at log offset {at}")
            raise Bad(f"command not acknowledged: {line.split()[0]} (log offset {at})")
        return at

    def drain(self):
        """The console's worker takes one job after the other: an answer to `clock` means that nothing is left before it."""
        for _ in range(5):
            try:
                self.send("clock")
                self.log("queue clear")
                return True
            except Lost:
                raise
            except Bad:
                pass
        return False

    def rows(self, at, ev):
        return [r for _, r in sum174.rows(self.port.part(at).decode("latin1")) if r["event"] == ev]

    def status(self):
        for _ in range(3):
            r = self.rows(self.send("torstatus"), "torstatus")
            if not r:
                time.sleep(2)
                r = self.rows(self.port.size() - 4000 if self.port.size() > 4000 else 0, "torstatus")
            if r:
                va = sum174.dir_va(r[-1], utc())
                if va:
                    self.va = va
                return r[-1], va
        return {}, None

    def figures(self):
        self.send("torarena")
        self.nap(2)
        self.send("mem")
        self.nap(1.5)

    def profile(self):
        """The directory requests with their times. The image keeps the first 128 of a boot: when they are full the row says nothing new."""
        if self.st.get("prof_full") == self.st.get("boots", 0):
            return
        at = self.send("torprof")
        self.nap(1)
        r = self.rows(at, "prof")
        if r and len(r[-1].get("reqs", [])) >= 128:
            self.st["prof_full"] = self.st.get("boots", 0)
            self.log("the image's list of directory requests is full: torprof is not asked any more in this boot")

    # ---- pieces of a case
    def from_start(self, at, timeout=60):
        """Where the new start's own row begins, or None. READY, the relay and the first open count only from there: after a stop was
        asked for, the old session still prints rows for about a second, the phase "ready" among them (#179: night 2026-12-28, case 69)."""
        if not self.wait(E("tor_start"), timeout, at):
            self.log("no row of the new start")
            return None
        return at + max(0, self.port.part(at).find(E("tor_start")))

    def ready_and_open(self, at):
        """READY, then the core's first onion open (its own rows; no open is added)."""
        at = self.from_start(at)
        if at is None:
            return False
        if not self.wait(READY, READY_S, at):
            self.log("no READY within 600 s")
            return False
        end = time.monotonic() + OPEN_S
        while time.monotonic() < end:
            t = self.port.part(at).decode("latin1")
            c = sum174.Case(t)
            o = sum174.open_facts(c, 0, None)
            if (o and o.get("works")) or any(r["phase"] == "ready" for _, r in c.phases()):
                break
            self.nap(3)
        self.nap(6)
        return True

    def wipe_row(self, at, timeout=3):
        """The wipe's row since `at`, whole; None if another task's print broke it."""
        end = time.monotonic() + timeout
        while True:
            got = [r for _, r in sum174.rows(self.port.part(at).decode("latin1")) if r["event"] == "region_wipe"]
            if got or time.monotonic() >= end:
                return got[-1] if got else None
            self.nap(0.1)

    def wipe(self):
        """#182: the secure wipe. Refused (a call of the device into Tor had not returned): asked again for up to 3 s. The reader counts the
        refusals from the rows. An image before #182 has no `why` in the row and no "torstopped"; its wipe looks at the same things itself."""
        end, n = None, 0
        while True:
            row = self.wipe_row(self.send("torwipe"))
            if row is None or row.get("rc") != sum174.WIPE_REFUSED:
                break
            n += 1
            end = end or time.monotonic() + WIPE_AGAIN_S
            self.log(f"wipe refused ({n}): {row.get('why') or 'no reason in this image'}")
            if time.monotonic() >= end:
                break
            if "why" in row:
                self.send("torstopped")
            self.nap(0.2)
        return n

    def stop_and_wipe(self):
        at = self.send("torcancelat 0")
        ok = self.wait(E("after_5s"), 90, at)
        self.running = False
        if not ok:
            raise Bad(f"the stop job did not end (log offset {at})")
        self.wipe()
        self.nap(2)
        self.figures()

    def set_load(self, on):
        if on == self.load:
            return
        if on:
            self.send("cpusample on")
        self.send("dispload on 3000 15000" if on else "dispload off")
        if not on:
            self.send("cpusample off")
        self.load = on

    # ---- cases
    def runner_error(self, e):
        """#180: an error of this script or its reader. The trace goes to soak.log; the case carries only the kind and the place (no value)."""
        self.log(traceback.format_exc())
        f = traceback.extract_tb(e.__traceback__)[-1]
        return f"fault of the runner: {type(e).__name__} in {f.name} ({Path(f.filename).name}:{f.lineno})"

    def case(self, kind, body, **meta):
        """Runs one case, writes where it is in the log and its verdict at once."""
        self.st["case"] += 1
        self.meta = {"n": self.st["case"], "kind": kind, "block": self.st["block"], "load": self.load, "run": self.st["run"], "at": f"{dt.datetime.now():%m-%d %H:%M:%S}", **meta}
        if self.fresh:
            self.meta["fresh_boot"], self.before, self.fresh = True, {"refused": 0, "escaped": 0}, False
        a = self.port.size()
        self.log(f"case {self.st['case']} {kind} block {self.st['block']} load {int(self.load)} {meta or ''}")
        self.save(f"case {self.st['case']} {kind}")
        fault, error = None, None
        try:
            body()
        except (Bad, Reset, End) as e:
            fault = e
            if isinstance(e, End):
                self.meta["ended_run"] = str(e)
            elif isinstance(e, Reset):
                self.meta["unexpected_boot"] = True
                time.sleep(15)   # the panic's text and the boot's first rows belong to this case
            else:
                self.meta.setdefault("invalid", []).append(str(e))
        except Exception as e:  # noqa: BLE001 - #180: this case is INVALID, Tor is stopped and wiped (recover), the night goes on
            error = self.meta["runner_error"] = self.runner_error(e)
            fault = Bad(error)
        time.sleep(0.5)
        self.meta["log"] = [a, self.port.size()]
        self.meta["end"] = f"{dt.datetime.now():%m-%d %H:%M:%S}"
        try:
            facts, self.before = sum174.judge(self.meta, self.port.part(a).decode("latin1"), self.before)
        except Exception as e:  # noqa: BLE001 - #180: the log is safe; the case is INVALID
            error = self.meta["runner_error"] = self.runner_error(e)
            fault = fault or Bad(error)
            facts = sum174.invalid(error)
        with (self.root / "cases.jsonl").open("a") as f:
            f.write(json.dumps(self.meta) + "\n")
        with (self.root / "results.jsonl").open("a") as f:
            f.write(json.dumps({**{k: v for k, v in self.meta.items() if k != "log"}, **facts}) + "\n")
        c = self.st["counts"].setdefault(kind, {})
        c[facts["verdict"]] = c.get(facts["verdict"], 0) + 1
        self.log(f"  -> {facts['verdict']} {facts['causes'] or ''}")
        self.save()
        if isinstance(fault, End):
            raise fault
        if facts.get("integrity") and not isinstance(fault, Reset):
            self.log(f"INTEGRITY {facts['integrity']}")
            self.serious()
        if fault:
            self.recover(fault)
        self.st["runner_errors"] = self.st.get("runner_errors", 0) + 1 if error else 0
        if self.st["runner_errors"] >= 3:
            raise End("three cases in a row failed by an error of the runner")
        return facts

    def serious(self):
        """A panic, a reset or an integrity error: the log is kept; the second one ends the run."""
        self.st["panics"] += 1
        n = self.st["panics"]
        shutil.copyfile(self.root / "runs" / self.st["run"] / "device.uart", self.root / f"fault-{n}.uart")
        self.save("fault")
        if n >= 2:
            self.hold()
            raise End("second panic, reset or integrity error: the board is held")

    def recover(self, fault):
        if isinstance(fault, Reset):
            self.log(f"RESET: {fault}")
            self.serious()
            self.restart_board()
        elif isinstance(fault, Lost) or self.port.lost:
            self.port_back()
        else:
            try:
                if not self.drain():
                    self.log("the queue does not clear: the board is reset")
                    self.restart_board()
                    return
                at = self.port.size()   # a known state: Tor stopped and wiped
                self.send("torcancelat 0")
                self.wait(E("after_5s"), 90, at)
                self.wipe()
                self.running = False
            except Lost:
                self.port_back()
            except Reset as e:
                self.recover(e)
            except Bad:
                self.restart_board()

    def esptool(self, *args):
        """board092.py's identity check (and the install), the board left in its ROM loader."""
        cfg = json.loads((self.root / "app.json").read_text())
        r = subprocess.run([sys.executable, "-B", str(HERE / "board092.py"), *args, str(self.root), "--identity-log", cfg["identity_log"],
                            "--candidate", str(self.root / "matched" / LABEL), "--hold"], capture_output=True, text=True, timeout=1800, creationflags=0x08000000)
        with (self.root / "board.log").open("a") as f:
            f.write(f"{dt.datetime.now():%m-%d %H:%M:%S} {args[0]} rc={r.returncode} {r.stdout.strip()[-120:]}\n")
        return r.returncode == 0

    def hold(self):
        self.port.close()
        subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32p4", "-p", PORT, "--after", "no-reset", "chip-id"], capture_output=True, timeout=120, creationflags=0x08000000)
        self.log("the board is held in its ROM loader")

    def port_back(self):
        """The port was gone: wait for the same bridge, check the board's identity, boot it."""
        self.log("PORT GONE: waiting")
        self.save("waiting for the serial port")
        self.port.close()
        while bridge() is None:
            if self.until and utc() > self.until:
                raise End("the serial port did not come back")
            time.sleep(5)
        time.sleep(5)
        if bridge() != self.st["bridge"]:
            raise End("another device is at COM8: nothing was sent")
        if not self.esptool("verify"):
            raise End("the identity check after the port's return failed")
        self.log("the same board: identity checked")
        self.port.open()
        self.restart_board()

    def restart_board(self):
        """EN pulsed: queue, load and Tor are gone. The boot is watched until READY or 60 s, then Tor is stopped and wiped."""
        self.boot(pulse=True)
        self.load = self.running = False
        try:
            self.wait(READY, 60, self.boot_at)
            self.stop_and_wipe()
        except Reset as e:
            self.recover(e)
        except Lost:
            self.port_back()
        except Bad as e:
            self.hold()
            raise End(f"the board does not answer after a reset: {e}") from e

    def boot(self, pulse):
        """A boot that was asked for: exactly one within 20 s, or it is a boot loop."""
        self.booting, self.boot_at = True, self.port.size()
        self.st["boots"] = self.st.get("boots", 0) + 1
        if pulse:
            self.port.en_pulse()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20:
            if self.port.lost:
                raise Lost("the serial port is gone")
            time.sleep(0.5)
        t = self.port.part(self.boot_at).decode("latin1")
        n = max(t.count('SG27 {"event":"boot"'), t.count('"event":"reset_reason"'))
        self.boot_seen, self.booting, self.fresh, self.load = self.port.size(), False, True, False
        if n > 1 or sum174.PANIC.search(t):
            self.hold()
            raise End("boot loop: the board is held")
        if n == 0:
            self.log("no boot row seen")

    # ---- the three kinds
    def cold(self, first=False):
        """`first`: series172.py's way through a restart (the card formatted, `torphone warm 12288`, `torgo`); then in the same boot."""
        def body():
            if self.running:
                raise Bad("Tor was running before a cold start")
            at = self.send("sdformat16")
            r = self.rows(at, "sdformat")
            if r and (r[-1].get("card_rc") or r[-1].get("fatfs_rc")):
                raise Bad(f"the card was not formatted: {r[-1].get('card_rc')} {r[-1].get('fatfs_rc')}")
            self.va, self.st["have_dir"] = None, False   # until a save is complete there is nothing to start warm from
            self.nap(3)
            load = self.meta["load"]
            if first:
                self.booting = True
                try:
                    self.send("torphone warm 12288")
                finally:
                    self.boot(pulse=False)
                self.fresh = False   # this boot belongs to this case
                if not self.wait(E("hold"), 60, self.boot_at):
                    raise Bad("the board did not wait for torgo")
                self.st["phone_boot"] = self.st["boots"]
                self.set_load(load)
            self.st["cold"].append(utc())
            self.save()
            at = self.send("torgo" if first else "torstart")
            self.running = True
            if self.ready_and_open(at):
                self.st["misses"] = 0
                if self.wait(E("dir_saved"), SAVE_S, at):
                    self.nap(1)
                    c = sum174.Case(self.port.part(at).decode("latin1"))
                    self.st["have_dir"] = any(sum174.saved_ok(r) for r in c.get("dir_saved"))
                self.nap(3)
                self.status()
                self.profile()
                self.figures()
            else:
                self.st["misses"] += 1
            self.stop_and_wipe()
        f = self.case("cold", body)
        if f.get("ready_s") and f["ready_s"] <= READY_S:
            self.st["misses"] = 0
        if self.st["misses"] >= 3:
            self.st["misses"] = 0
            self.st["pauses"] += 1
            self.log(f"three cold starts in a row without READY: pause {self.st['pauses']}")
            if self.st["pauses"] >= 2:
                raise End("twice three cold starts in a row without READY")
            self.save("pause of 30 minutes")
            self.idle(1800)
        return f

    def warm(self):
        """A connector: Tor started with the stored directory."""
        def body():
            at = self.send("torstart")
            self.running = True
            self.ready_and_open(at)
            self.status()
            self.figures()
        return self.case("warm", body)

    def cycle(self, streams):
        def body():
            if streams:
                for i in range(3):
                    self.send(f"xopen {i} 5223 60000 {{o}}")
                self.nap(3)
                r = self.rows(self.send("xlist"), "xlist")
                self.meta["streams"] = [r[-1].get("open"), r[-1].get("live")] if r else None
            self.status()
            self.figures()
            at = self.send("torarenastop")
            if not self.wait(E("arena_restart"), 90, at):
                raise Bad(f"the stop job did not end (log offset {at})")
            self.ready_and_open(at)
            if streams:
                self.send("xclose 8")
            self.profile()
            self.figures()
        return self.case("cycle", body, want_streams=3 if streams else 0)

    def refresh(self, full):
        def body():
            _, va = self.status()
            self.meta["va_before"] = va
            hour = int(utc() // 3600) * 3600
            if va and va >= hour:
                self.meta.update(va_after=va, nothing_newer="the directory in use is already this hour's")
                return
            at = self.send("torupdatefull" if full else "torupdate")
            self.meta["asked"] = True
            if full:
                self.st["full"].append(utc())
            end, now_va = time.monotonic() + 900, va
            while time.monotonic() < end:
                self.nap(10)
                _, now_va = self.status()
                if now_va and va and now_va > va:
                    break
                t = self.port.part(at).decode("latin1")
                why = self.nothing_newer(t)
                if why and time.monotonic() > end - 720:   # asked three minutes ago or more
                    self.meta["nothing_newer"] = why
                    break
            self.meta["va_after"] = now_va
            if now_va and va and now_va > va:
                stop = time.monotonic() + SAVE_S
                while time.monotonic() < stop:
                    if any((r.get("saved") or {}).get("newest_va", 0) >= now_va for r in self.rows(at, "dir_saved")):
                        break
                    self.nap(5)
            self.nap(3)
            self.profile()
            self.figures()
        return self.case("refresh", body, full=full)

    @staticmethod
    def nothing_newer(t):
        """The consensus requests since the refresh was asked: all answered, none with something newer, no download error."""
        n = t.count("dirreq path=/tor/status-vote/current")
        if not n or "error while downloading" in t or 'dirmgr::bootstrap: 1: Downloading microdesc' in t:
            return None
        idle = [r["phase"] for _, r in sum174.rows(t[-60000:]) if r["event"] == "phase"][-1:] != ["dir_update"]
        return f"{n} consensus requests, none brought a newer one" if idle and ("Unable to advance downloading state" in t or "Directory is complete" in t) else None

    # ---- the plan
    def cold_allowed(self):
        t = [x for x in self.st["cold"] if utc() - x < 3600]
        return len(t) < COLD_HOUR and len(self.st["cold"]) < COLD_ALL and (not t or utc() - t[-1] >= COLD_GAP_S)

    def over(self):
        return self.until is not None and utc() >= self.until

    def idle(self, s):
        end = time.monotonic() + s
        while time.monotonic() < end and not self.over():
            try:
                self.nap(min(60, max(0.1, end - time.monotonic())))
            except (Reset, Bad) as e:
                self.recover(e)
            self.save()

    def ensure_running(self):
        if not self.running:
            self.warm()

    def ensure_stopped(self):
        if self.running:
            self.case("stop", self.stop_and_wipe)

    def due(self):
        """A newer directory can be at the caches now: the hour's own from minute 45 on, an older one at once."""
        if self.va is None:
            return False
        hour = int(utc() // 3600) * 3600
        return self.va < hour and utc() - hour >= 2700 or self.va < hour - 3600

    def block(self):
        self.st["block"] += 1
        b = self.st["block"]
        load, full, streams = b % 2 == 0, b % 4 == 0, b % 4 in (3, 0)
        self.log(f"=== block {b}: load {int(load)}, full refresh {int(full)}, streams {int(streams)}")
        colds, cycles, refresh, row, waited = 4, 5, True, 0, 0
        if self.load != load:
            try:
                self.set_load(load)
            except (Bad, Reset) as e:
                self.recover(e)
        while (colds or cycles or refresh) and not self.over():
            if shutil.disk_usage(self.root).free < 2 << 30:
                raise End("less than 2 GiB free on the log's drive")
            if self.load != load:   # after a reset
                try:
                    self.set_load(load)
                except (Bad, Reset) as e:
                    self.recover(e)
                    continue
            minute = utc() % 3600 / 60
            hour = int(utc() // 3600) * 3600
            keep = refresh and 18 <= minute < 45 and self.va is not None and self.va < hour   # this directory is due at minute 45: a cold start could fetch the new one
            may_full = not full or not self.st["full"] or utc() - self.st["full"][-1] >= 3600
            if refresh and self.due() and may_full and self.st.get("have_dir", True):
                self.ensure_running()
                if self.running and self.due():
                    self.refresh(full)
                    refresh, row = False, 0
            elif colds and self.cold_allowed() and not keep and not (row >= 2 and cycles > 2):
                self.ensure_stopped()
                if not self.running:
                    self.cold(first=self.st.get("phone_boot") != self.st.get("boots", 0))
                    colds, row = colds - 1, row + 1
            elif cycles and self.st.get("have_dir", True):
                self.ensure_running()
                if self.running:
                    self.cycle(streams)
                    cycles, row = cycles - 1, 0
            elif colds and len(self.st["cold"]) >= COLD_ALL:
                colds = 0
            else:
                self.save("waiting for the next case (a newer directory, or the next cold start allowed)")
                self.idle(30)
                waited += 1
                if waited > 160:   # 80 minutes: nothing will come (for example no directory at all)
                    self.log(f"block {b} ends without: cold {colds}, cycles {cycles}, refresh {refresh}")
                    break

    def main(self):
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)   # no sleep while this process runs
        app = self.root / "matched" / LABEL / "sg_desk_device.bin"
        if hashlib.sha256(app.read_bytes()).hexdigest() != APP:
            raise SystemExit("not the image r172e")
        if not self.st["bridge"]:
            raise SystemExit("no identity check yet: --install first")
        self.st["run"] = f"S174{chr(ord('a') + self.st.setdefault('runs', 0))}"
        self.st["runs"] += 1
        self.port = Port(self.root / "runs" / self.st["run"], self.st["bridge"])
        self.log(f"--- run {self.st['run']} pid {os.getpid()} until {self.until and dt.datetime.fromtimestamp(self.until)} blocks {self.max_blocks}")
        why = "finished"
        try:
            if self.st.get("held"):   # after the install: the first boot is watched until READY or 60 s
                self.st["held"] = False

                def first():
                    self.boot(pulse=True)
                    self.running = True
                    self.meta["fresh_boot"], self.before, self.fresh = True, {"refused": 0, "escaped": 0}, False
                    if not self.wait(READY, 60, self.boot_at):
                        self.log("no READY within 60 s of the first boot (no loop)")
                    self.ready_and_open(self.boot_at)
                    self.status()
                    self.figures()
                self.case("warm", first)
            else:
                try:
                    self.boot_seen = self.port.size()
                    self.load = True   # a known state, whatever the run before left
                    self.set_load(False)
                    self.stop_and_wipe()
                except (Bad, Reset) as e:
                    self.recover(e)
            n = 0
            while not self.over() and (self.max_blocks is None or n < self.max_blocks):
                self.block()
                n += 1
            if self.running:
                self.case("stop", self.stop_and_wipe)
            self.set_load(False)
            self.figures()
        except End as e:
            why = str(e)
        except (Bad, Reset) as e:
            why = f"at the end: {e}"
        self.log(f"END: {why}")
        self.st["end"] = why
        self.save("ended")
        self.port.stop = True
        time.sleep(0.3)
        self.port.close()
        r = subprocess.run([sys.executable, "-B", str(HERE / "sum174.py"), str(self.root), "--cases"], capture_output=True, text=True, timeout=1800, creationflags=0x08000000)
        (self.root / f"summary-{self.st['run']}.md").write_text(r.stdout + r.stderr, encoding="utf-8")


def selftest():
    for w in ("torstart", "torarenastop", "torupdatefull", "xopen 1 5223 60000 {o}", "dispload on 3000 15000", "mem", "clock"):
        ack_of(w)
    r = Run.__new__(Run)
    r.st, r.until, r.va = {"cold": [utc() - 3601, utc() - 2500, utc() - 1500, utc() - 601], "full": []}, None, None
    assert r.cold_allowed()
    r.st["cold"].append(utc() - 600)
    assert not r.cold_allowed()   # four in the hour
    r.st["cold"] = [utc() - 599]
    assert not r.cold_allowed()   # the gap
    r.st["cold"] = [0.0] * 90
    assert not r.cold_allowed()
    real, base = globals()["utc"], 1798200000 // 3600 * 3600
    try:
        for va, minute, want in ((base - 3600, 44, False), (base - 3600, 46, True), (base, 46, False), (base - 7200, 5, True), (None, 50, False)):
            globals()["utc"] = lambda m=minute: base + m * 60
            r.va = va
            assert r.due() is want, (va, minute)
    finally:
        globals()["utc"] = real
    print("PASS selftest")


if __name__ == "__main__":
    if sys.argv[1] == "--selftest":
        selftest()
        sys.exit()
    root = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(root / "py"))   # pyserial and esptool, copied to this drive; a detached start has no environment of ours
    os.environ.update(PYTHONPATH=str(root / "py"), PYTHONUTF8="1")
    opt = dict(zip(sys.argv[2::2], sys.argv[3::2]))
    until = dt.datetime.fromisoformat(opt["--until"]).timestamp() if "--until" in opt else None
    run = Run(root, until, int(opt["--blocks"]) if "--blocks" in opt else None)
    if "--install" in sys.argv:
        b = bridge()
        ok = b and run.esptool("install")
        if ok:
            run.st.update(bridge=b, held=True, end=None)
        run.save("installed, held" if ok else "install failed")
        print("PASS installed, held" if ok else "FAIL install")
        sys.exit(0 if ok else 1)
    try:
        run.main()
    except BaseException:
        import traceback
        run.log(traceback.format_exc())
        run.st["end"] = "the runner failed: see soak.log"
        run.save("failed")
        raise
