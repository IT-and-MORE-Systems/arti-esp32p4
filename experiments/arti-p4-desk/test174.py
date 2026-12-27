"""#174 (host only): soak174.py against a made-up board and a virtual clock: a whole night in a few seconds, and each fault once.
  python -B test174.py      no serial port is opened, nothing is flashed"""
import json
import sys
import tempfile
import time as real
from pathlib import Path
import soak174 as k


class Clock:
    """Sleeping moves the clock; nothing waits."""

    def __init__(self, at):
        self.t = at

    def time(self):
        return self.t

    monotonic = time

    def sleep(self, s):
        self.t += max(s, 0.001)


class Board:
    """Answers the console words with the rows that the runner and the judge read."""

    def __init__(self, clock, faults=()):
        self.c, self.faults, self.later, self.buf = clock, list(faults), [], bytearray()
        self.lost, self.stop, self.p, self.va, self.saved, self.on, self.begin, self.boot_t, self.n = False, False, self, None, None, False, clock.t, clock.t, 0
        self.reads, self.written, self.starts = 0, [], 0

    # the Port's side
    def tick(self):
        due = [x for x in self.later if x[0] <= self.c.t]
        self.later = [x for x in self.later if x[0] > self.c.t]
        for _, _, text, act in sorted(due, key=lambda x: x[:2]):
            self.buf += (text + "\r\n").encode() if text else b""
            if act:
                act()

    def size(self):
        self.tick()
        return len(self.buf)

    def part(self, a, b=None):
        self.tick()
        return bytes(self.buf[a:b])

    def open(self):
        self.lost = False

    def close(self):
        pass

    def en_pulse(self):
        self.later = []
        self.boot()

    # the board's side
    def ms(self, dt=0.0):
        return int((self.c.t + dt - self.boot_t) * 1000)

    def say(self, dt, tag, row, act=None):
        self.n += 1
        self.later.append((self.c.t + dt, self.n, f"{tag} {json.dumps(row, separators=(',', ':'))}" if row else "", act))

    def boot(self, hold=False):
        self.boot_t, self.on = self.c.t, False
        self.say(1, "SG27", {"event": "reset_reason", "code": 1})
        self.say(1.1, "SG27", {"event": "boot", "elf_sha256": "x"})
        if hold:
            self.say(3, "SG104", {"event": "hold", "seconds": 900})
        else:
            self.say(4, "", None, self.start)

    def fetch(self):
        """The caches have an hour's directory 30 minutes after it."""
        return int((self.c.t - 1800) // 3600) * 3600

    def start(self):
        self.on, cold = True, self.saved is None
        self.starts += 1
        never = "no ready" in self.faults and cold
        self.say(0.1, "SG82", {"event": "tor_start", "res": {"internal": [252000, 236000, 180000]}})
        self.say(0.2, "SG96", {"event": "phase", "phase": "guards_load", "ms": self.ms(0.2), "stored": 0})
        self.say(1, "SG82", {"event": "dir_loaded", "loaded": {"slot": None if cold else 0, "rejected": [[0, "no valid header"]] if cold else []}})
        r = 95 if cold else 24
        self.say(2, "SG96", {"event": "phase", "phase": "dir_consensus" if cold else "dir_stored", "ms": self.ms(2), "stored": int(not cold)})
        if never:
            return
        if cold:
            self.va = self.fetch()
        self.say(r, "SG82", {"event": "tor_ready", "since_start_ms": r * 1000, "res": {"t_ms": self.ms(r)}})
        self.say(r, "SG82", {"at": "ready", "event": "guards_same", "in_use": 1, "loaded": 1, "primary": 1})
        self.say(r + 0.1, "SG96", {"event": "phase", "phase": "relay_connect", "ms": self.ms(r + 0.1), "stored": 1})
        self.say(r + 4, "SG82", {"at": self.ms(r + 4), "event": "stream_open", "iso": "a", "ms": 3000, "onion": True, "purpose": 0, "rc": 0})
        self.say(r + 8, "SG96", {"event": "phase", "phase": "ready", "ms": self.ms(r + 8), "stored": 1})
        if cold:
            self.save(r + 60)

    def save(self, dt):
        va = self.va

        def done():
            self.saved = va
        self.say(dt, "SG82", {"compact": {"saved": {"ms": 5000}}, "event": "dir_saved", "res": {"t_ms": self.ms(dt)}, "saved": {"ms": 30000, "newest_va": va}}, done)

    def down(self, tag):
        self.later = []
        self.on = False
        self.say(0.8, "SG82", {"event": "state_last", "ok": True, "since_stop": 1})
        self.say(0.9, "SG156", {"event": "tor_stopped", "after": tag, "rc": 0, "ms": 800})

    def wipe(self, dt, tag):
        self.say(dt, "SG131", {"event": "region_wipe", "tag": tag, "rc": 0, "left_blocks": 500, "left_bytes": 40000, "not_wiped": 0, "threads_alive": 0, "intact": 1})

    def write(self, line):
        if self.lost:
            raise k.Lost("the serial port is gone")
        if not line:
            return
        self.written.append((self.c.t, line))
        f = self.faults[0] if self.faults else None
        if f and f.startswith("swallow ") and line.startswith(f[8:]):
            self.faults.pop(0)
            return
        if f and f.startswith("reset at ") and line.startswith(f[9:]):
            self.faults.pop(0)
            self.later = []
            self.boot()
            return
        if f and f.startswith("port at ") and line.startswith(f[8:]):
            self.faults.pop(0)
            self.lost = True
            return
        w = line.split()[0]
        if w == "torstart":
            self.say(0.2, "SG108", {"event": "torstart", "rc": 0})
            self.start()
        elif w == "torcancelat":
            self.down("cancel")
            self.say(0.05, "SG107", {"event": "cancel_asked"})
            self.say(7, "SG107", {"event": "after_5s"})
        elif w == "torwipe":
            self.wipe(0.3, "ask")
        elif w == "torarenastop":
            self.down("arena_stop")
            self.say(0.05, "SG82", {"event": "tor_stopping"})
            self.wipe(1.2, "after_stop")
            self.say(2, "SG113", {"event": "arena_restart", "start_rc": 0}, self.start)
        elif w == "sdformat16":
            self.saved = self.va = None
            self.say(0.1, "SG104", {"event": "sdformat", "card_rc": 0, "fatfs_rc": 0})
        elif w == "torphone":
            self.say(0.1, "SG96", {"event": "cold_dir_restart"}, lambda: self.boot(hold=True))
        elif w == "torgo":
            self.say(0.1, "SG104", {"event": "torgo"}, self.start)
        elif w == "dispload":
            self.say(0.1, "SG115", {"event": "dispload", "on": "on" in line.split()})
        elif w == "cpusample":
            self.say(0.1, "SG115", {"event": "cpusample", "on": "on" in line.split()})
        elif w.startswith("torupdate"):
            self.say(0.1, "SG82", {"event": "dir_update_asked"})
            if self.fetch() > (self.va or 0):
                def newer():
                    self.va = self.fetch()
                    self.save(50)
                self.say(30, "", None, newer)
            else:
                self.buf += b" INFO lab088: dirreq path=/tor/status-vote/current x\n WARN tor_dirmgr::bootstrap: Unable to advance downloading state n_attempts=1\n"
        elif w == "torstatus":
            self.say(0.1, "SG96", {"event": "torstatus", "public": {"leak_direct_tcp": 0}, "unlocked": {"dir_age_min": int((self.c.t - self.va) / 60) if self.va else -1}})
        elif w == "torprof":
            self.say(0.1, "SG82", {"event": "prof", "reqs": [], "tag": "asked"})
        elif w == "torarena":
            self.say(0.1, "SG130", {"event": "region", "tag": "ask", "refused": 0, "escaped": 0, "peak": 5, "largest_free": 9, "stacks": [1]})
        elif w == "mem":
            self.say(0.1, "SG92", {"event": "mem", "tag": "asked", "internal": [250000, 230000, 180000]})
        elif w == "clock":
            self.say(0.1, "SG82", {"clock": {}, "event": "clock", "tag": "asked"})
        elif w == "xopen":
            assert "{" not in line and line.split()[4] == "HOST.onion", line
            self.say(3, "SG172", {"event": "xopen", "slot": int(line.split()[1]), "rc": 0})
        elif w in ("xlist", "xclose"):
            self.say(0.1, "SG172", {"event": "xlist", "open": 3, "live": 3})
        else:
            raise AssertionError(line)


def night(faults, hours, blocks=None, bridge="b"):
    clock = Clock(1798189200.0 + 300)   # 10:05
    root = Path(tempfile.mkdtemp(prefix="t174-"))
    (root / "matched" / k.LABEL).mkdir(parents=True)
    (root / "matched" / k.LABEL / "sg_desk_device.bin").write_bytes(b"x")
    (root / "exits172.json").write_text('{"o": "HOST.onion"}')
    (root / "state.json").write_text(json.dumps({"bridge": "b", "held": True}))
    board = Board(clock, faults)
    held = []

    def port(folder, want):
        folder.mkdir(parents=True)
        return board
    keep = k.time, k.Port, k.bridge, k.APP, k.Run.esptool, k.Run.hold, k.subprocess.run
    k.time, k.Port, k.bridge, k.APP = clock, port, lambda: bridge, k.hashlib.sha256(b"x").hexdigest()
    k.Run.esptool = lambda self, *a: True
    k.Run.hold = lambda self: held.append(1)
    k.subprocess.run = lambda *a, **kw: type("R", (), {"stdout": "", "stderr": ""})()
    size = board.size

    def disk():   # the log on the disk, as the real port writes it
        f = root / "runs" / "S174a" / "device.uart"
        f.write_bytes(bytes(board.buf))
        return size()
    try:
        run = k.Run(root, clock.t + hours * 3600, blocks)
        old_serious = run.serious
        run.serious = lambda: (disk(), old_serious())
        run.main()
    finally:
        k.time, k.Port, k.bridge, k.APP, k.Run.esptool, k.Run.hold, k.subprocess.run = keep
        disk()
    st = json.loads((root / "state.json").read_text())
    res = [json.loads(x) for x in (root / "results.jsonl").read_text().splitlines()]
    return st, res, board, held, (root / "soak.log").read_text(encoding="utf-8"), clock


def check(name, faults, hours, blocks=None, **kw):
    t = real.time()
    st, res, b, held, log, clock = night(faults, hours, blocks, **kw)
    cold = st["cold"]
    assert all(sum(x - 3600 < y <= x for y in cold) <= 4 for x in cold), "more than 4 cold starts in an hour"
    assert len(cold) <= 90
    assert all(y - x >= 3600 for x, y in zip(st["full"], st["full"][1:])), "two full refreshes in an hour"
    assert not any("6 5223" in w for _, w in b.written)
    print(f"{name}: end '{st['end']}', blocks {st['block']}, cold {len(cold)}, cases {st['counts']}, faults left {b.faults}, held {len(held)} ({real.time() - t:.1f} s)")
    return st, res, b, held, log


def main():
    st, res, b, held, log = check("a night without faults", [], 22)
    bad = [(r["n"], r["kind"], r["causes"]) for r in res if r["verdict"] not in ("CLEAN",)]
    assert not bad, bad[:5]
    assert not b.on and st["end"] == "finished"
    assert st["block"] >= 12 and len(st["full"]) >= 3
    on = {r["block"] for r in res if r.get("load") and r["kind"] == "cycle"}
    assert all(x % 2 == 0 for x in on) and on
    st, res, b, *_ = check("a swallowed stop", ["swallow torarenastop"], 6, 1)
    assert [r["verdict"] for r in res].count("INVALID") == 1 and b.faults == [] and st["counts"]["cycle"]["CLEAN"] >= 4
    st, res, b, *_ = check("a swallowed torstart", ["swallow torstart"], 6, 1)
    assert [r["verdict"] for r in res].count("INVALID") == 1
    st, res, b, held, _ = check("one reset", ["reset at torupdate"], 6, 2)
    assert st["panics"] == 1 and not held and st["end"] == "finished"
    st, res, b, held, _ = check("two resets", ["reset at torarenastop", "reset at torupdate"], 6, 3)
    assert st["panics"] == 2 and held and st["end"].startswith("second panic")
    st, res, b, held, log = check("the port goes and comes back", ["port at torarenastop"], 6, 1)
    assert "identity checked" in log and [r["verdict"] for r in res].count("INVALID") == 1 and st["end"] == "finished"
    st, res, b, held, _ = check("another device at COM8", ["port at torarenastop"], 6, 1, bridge="other")
    assert "nothing was sent" in st["end"]
    st, res, b, held, _ = check("no READY in any cold start", ["no ready"], 22)
    assert st["pauses"] == 2 and "without READY" in st["end"]
    assert b.starts == 1 + 6, "a start without a stored directory outside the budget"
    print("PASS test174")


if __name__ == "__main__":
    sys.exit(main())
