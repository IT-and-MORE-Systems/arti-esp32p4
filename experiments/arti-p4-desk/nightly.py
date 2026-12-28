"""#178 (LAB ONLY): the nightly soak on COM8, by itself. Host script only; what "clean" means is docs/engineering/174-definition.md with the
departures of docs/engineering/178-definition.md. Port, commands, faults and the kinds cold, refresh, cycle and stop are soak174.py's, the kept
directories series175.py's, the two kinds of case (c) and their reader series176.py's. New here: the night's order, the guards of the start,
HELD and PAUSE, the summary and the logs' keeping. No new console command, no new image.

  python -B nightly.py setup HOME FROM176         once: the tools, the image r175f and the private inputs copied into HOME
  python -B nightly.py run HOME                   the night, until the next 07:00 (the scheduled task's command)
  python -B nightly.py run HOME --trial --until 2026-12-28T15:00     a short run by day, never counted
  python -B nightly.py summary HOME               summary.md written again from persist.json
  python -B nightly.py --selftest PRIVATE_174 PRIVATE_176     without a board: the order, the guards, the reader against both runs

HOME (private, outside the repository): config.json, identity.log, protected-before.bin, exits172.json, matched/r175f/, tool/ (this script and
what it imports), nights/NAME/ (one per night), persist.json, summary.md, launcher.log. A file HOME/PAUSE stops the next start; HOME/HELD is
written when the board is held and stops every later start until it is removed by hand. Only COM8 is opened, and only if its USB bridge is the
one of the identity check."""
import ctypes
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import series175 as z  # noqa: E402
import series176 as y  # noqa: E402
import soak174 as k  # noqa: E402
import sum174 as s  # noqa: E402
from soak174 import E, Bad, End, Reset  # noqa: E402

LABEL = "r175f"
APP = "91f023a02c4ce41fba1e8d186409a09c623470ba0b8fb75be67d18096a259340"
TOOLS = ("nightly.py", "soak174.py", "series175.py", "series176.py", "sum174.py", "board092.py", "moments176.json")
IMAGE = ("bootloader/bootloader.bin", "partition_table/partition-table.bin", "sg_desk_device.bin", "sg_desk_device.elf", "flasher_args.json", "identity.json")
END_HOUR = 7
COLD_LEFT, FRESH_LEFT, CYCLE_LEFT = 35 * 60, 25 * 60, 10 * 60   # seconds before the end after which no such case begins
HARD_AFTER = 8 * 60
GAP_AGE = y.GAP_AGE            # minutes after the valid-after: (150, 161.5)
KEEP_NIGHTS = 14
COUNTED = ("cold", "refresh", "cycle")
KINDS176 = ("warm", "stop", "prep", "gap")


# ---------------------------------------------------------------- the reader

def judge(meta, text, before=None, after_text="", _base=s.judge):
    """series176.py's reader (which is sum174.py's for cold, refresh and cycle), with the departures of 178-definition.md."""
    f, counters = _base(meta, text, before, after_text)
    kind, load = meta["kind"], meta.get("load", False)
    more = []
    if kind in KINDS176:
        limit = 3000 if load else 2000
        if (f.get("stop_ms") or 0) > limit and not any("stopped after" in c for c in f["causes"]):
            more.append(f"stopped after {f['stop_ms']} ms (limit {limit})")
        if (f.get("ready_s") or 0) > k.READY_S:
            more.append(f"READY after {f['ready_s']} s")
    if more and f["verdict"] != "INVALID":
        f["causes"] = (f["causes"] if f["verdict"] == "NOT CLEAN" else []) + more
        f["verdict"] = "NOT CLEAN"
    if kind == "prep" and f["verdict"] != "INVALID" and not f.get("left_out"):
        f["also"], f["verdict"], f["causes"] = f["causes"], "INVALID", ["nothing was missing at the save, or its row is unreadable"]
    return f, counters


s.judge = judge


def clean_text(x):
    """For the summary: no address, no onion name, no long key, no path."""
    x = re.sub(r"[a-z2-7]{16,}\.onion", "[onion]", str(x))
    x = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "[address]", x)
    x = re.sub(r"\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b", "[mac]", x)
    x = re.sub(r"\$?\b[0-9a-fA-F]{32,}\b", "[hex]", x)
    x = re.sub(r"[A-Za-z]:\\[^\s'\"]+|/(?:c|d)/[^\s'\"]+", "[path]", x)
    return x.replace("|", "/")[:200]


# ---------------------------------------------------------------- the night

class Night(y.Run):
    def __init__(self, root, until, home, trial=False):
        super().__init__(root, until, until + HARD_AFTER)
        self.home, self.trial = home, trial
        p = home / "persist.json"
        d = json.loads(p.read_text()) if p.exists() else {}
        self.c_done = bool(d.get("c_done"))
        if not trial:   # the blocks' rotation goes on from night to night, so that every kind of block comes up
            self.st["block"] = d.get("block", 0)
        self.st.setdefault("floor_boot", None)

    # ---- the board
    def esptool(self, *args):
        ok = board(self.home, self.root, *args, candidate=True)
        return ok

    def hold(self):
        super().hold()
        (self.home / "HELD").write_text(f"{dt.datetime.now():%Y-%m-%d %H:%M} night {self.root.name}: the board is held in its ROM loader. Look at the logs, then delete this file.\n")

    def case(self, kind, body, **meta):
        f = super().case(kind, body, **meta)
        if f.get("integrity") and not self.st.get("damage_held"):
            self.st["damage_held"] = True
            self.log(f"damaged heap or wipe: {f['integrity']}")
            self.hold()
            raise End("damaged heap or wipe: the board is held")
        return f

    def cold(self, first=False):
        """As the measured runs of r175f did it: in the running boot, without `torphone`. The card is formatted, so no copy is left."""
        self.st["kept"] = [None, None]
        return k.Run.cold(self, first=False)

    # ---- case (c)
    def pending(self):
        """Minutes since the valid-after of the directory kept for `gap`, or None."""
        va = self.st["kept"][0]
        return None if va is None else (y.utc() - va) / 60

    def drop_c(self, why):
        self.log(f"case (c): {why}")
        self.st["kept"][0] = None
        self.floor_off()
        self.save()

    def floor_off(self):
        if self.st.get("floor_boot") is not None:
            self.st["floor_boot"] = None
            try:
                self.send("torfloorstay off")
            except (Bad, Reset) as e:
                self.recover(e)

    def floor_on(self):
        """The switch is gone with every boot: set again while a copy waits."""
        if self.st.get("floor_boot") != self.st.get("boots", 0):
            try:
                self.send("torfloorstay on")
                self.st["floor_boot"] = self.st.get("boots", 0)
            except (Bad, Reset) as e:
                self.recover(e)

    def case_c_prep(self):
        """Once a night until a `gap` has counted: the forced save, then a whole directory for the card."""
        if self.c_done or (not self.trial and self.until - y.utc() < 190 * 60):
            return
        self.ensure_stopped()
        self.switch(True)
        self.st["floor_boot"] = self.st.get("boots", 0)
        f = self.prep()
        self.log(f"case (c) prep: {f['verdict']}, {f.get('left_out')} microdescriptors left out")
        if self.st.get("mend"):
            self.mend()
        if self.st["kept"][0] is None:
            self.floor_off()

    def case_c_gap(self):
        self.ensure_stopped()
        self.switch(True)
        self.st["floor_boot"] = self.st.get("boots", 0)
        f = self.gap()
        if f["verdict"] in ("CLEAN", "NOT CLEAN"):
            self.c_done = True
            self.st["c_counted"] = f["verdict"]
        self.drop_c(f"gap: {f['verdict']} {f['causes']}")

    # ---- the order
    def left(self):
        return self.until - y.utc()

    def block(self):
        """soak174.py's block (4 cold starts, 1 refresh, 5 cycles; load in even ones, a full refresh every 4th, three more streams in
        blocks 3, 4, 7, 8), with the end of the night and case (c) in it."""
        self.st["block"] += 1
        b = self.st["block"]
        load, full, streams = b % 2 == 0, b % 4 == 0, b % 4 in (3, 0)
        self.log(f"=== block {b}: load {int(load)}, full refresh {int(full)}, streams {int(streams)}")
        colds, cycles, refresh, row, waited = 4, 5, True, 0, 0
        while (colds or cycles or refresh) and not self.over():
            if shutil.disk_usage(self.root).free < 2 << 30:
                raise End("less than 2 GiB free on the log's drive")
            age = self.pending()
            if age is not None:
                if age > GAP_AGE[1]:
                    self.drop_c(f"its window passed ({age:.0f} minutes)")
                    continue
                if age >= GAP_AGE[0]:
                    self.case_c_gap()
                    continue
                self.floor_on()
                if age >= GAP_AGE[0] - 4:
                    self.save("waiting for the window of case (c)")
                    self.idle(30)
                    continue
            if self.load != load:
                try:
                    self.set_load(load)
                except (Bad, Reset) as e:
                    self.recover(e)
                    continue
            minute = y.utc() % 3600 / 60
            hour = int(y.utc() // 3600) * 3600
            keep = refresh and 18 <= minute < 45 and self.va is not None and self.va < hour
            may_full = not full or not self.st["full"] or y.utc() - self.st["full"][-1] >= 3600
            if refresh and self.due() and may_full and self.st.get("have_dir", True) and self.left() >= FRESH_LEFT and (age is None or age < GAP_AGE[0] - 30):
                self.ensure_running()
                if self.running and self.due():
                    self.refresh(full)
                    refresh, row = False, 0
            elif colds and age is None and self.left() >= COLD_LEFT and self.cold_allowed() and not keep and not (row >= 2 and cycles > 2):
                self.ensure_stopped()
                if not self.running:
                    self.cold()
                    colds, row = colds - 1, row + 1
            elif (cycles or age is not None) and self.st.get("have_dir", True) and self.left() >= CYCLE_LEFT:
                self.ensure_running()
                if self.running:
                    self.cycle(streams)
                    cycles, row = max(0, cycles - 1), 0
            elif colds and age is None and (len(self.st["cold"]) >= k.COLD_ALL or self.left() < COLD_LEFT):
                colds = 0
            elif self.left() < CYCLE_LEFT:
                break
            else:
                self.save("waiting for the next case (a newer directory, or the next cold start allowed)")
                self.idle(30)
                waited += 1
                if waited > 160:
                    self.log(f"block {b} ends without: cold {colds}, cycles {cycles}, refresh {refresh}")
                    break

    def first_boot(self):
        def first():
            self.boot(pulse=True)
            self.running = True
            self.meta["fresh_boot"], self.before, self.fresh = True, {"refused": 0, "escaped": 0}, False
            self.go()
            if not self.wait(k.READY, 60, self.boot_at):
                self.log("no READY within 60 s of the first boot (no loop)")
            self.ready_and_open(self.boot_at)
            self.status()
            self.figures()
        self.case("warm", first)

    def night(self):
        """The order of one night; the port is open. Returns why it ended."""
        why = "finished"
        try:
            self.first_boot()
            self.ensure_stopped()
            self.case_c_prep()
            while not self.over() and self.left() >= CYCLE_LEFT:
                self.block()
        except End as e:
            why = str(e)
        except (Bad, Reset) as e:
            why = f"at the end: {e}"
        except Exception as e:  # noqa: BLE001 - a fault of this script must not leave Tor and the load running
            import traceback
            self.log(traceback.format_exc())
            why = f"the runner failed: {type(e).__name__}"
        if not (self.home / "HELD").exists():
            try:   # the end: Tor stopped and wiped, load off, whatever ended the run
                self.hard = None
                if self.running:
                    self.case("stop", self.stop_and_wipe)
                self.set_load(False)
                self.figures()
                if self.st.get("floor_boot") is not None:
                    self.floor_off()
            except (End, Bad, Reset) as e:
                why += f"; the end was not clean: {e}"
                if not (self.home / "HELD").exists():
                    try:
                        self.hold()
                    except Exception as x:  # noqa: BLE001
                        why += f" (and the board could not be held: {x})"
        return why


# ---------------------------------------------------------------- the guards of a start

def say(home, text):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {text}"
    with (home / "launcher.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def board(home, root, step, candidate=False):
    """board092.py with the identity check, the board left in its ROM loader."""
    cfg = json.loads((home / "config.json").read_text())
    args = [sys.executable, "-B", str(HERE / "board092.py"), step, str(home), "--identity-log", cfg["identity_log"], "--hold"]
    if candidate:
        args += ["--candidate", str(home / "matched" / LABEL)]
    r = subprocess.run(args, capture_output=True, text=True, timeout=1800, creationflags=0x08000000)
    with (root / "board.log").open("a") as f:
        f.write(f"{dt.datetime.now():%m-%d %H:%M:%S} {step} candidate={int(candidate)} rc={r.returncode} {clean_text((r.stdout + r.stderr).strip()[-200:])}\n")
    return r.returncode == 0


def com_free():
    import serial
    try:
        p = serial.Serial(port=None, baudrate=115200, timeout=0.1)
        p.dtr = p.rts = False
        p.port = k.PORT
        p.open()
        p.close()
        return True
    except (OSError, serial.SerialException):
        return False


def close(port):
    """The serial port and the two files it writes: soak174.py leaves those to the process's end, and Windows keeps them locked."""
    port.close()
    port.out.close()
    port.times.close()


def may_start(home, bridge=None, free=None, check=None):
    """Why this start must not happen, or None. The order matters: nothing is sent to a board that is not the desk board."""
    bridge, free = bridge or k.bridge, free or com_free
    if (home / "HELD").exists():
        return "HELD: the board was held; remove the file HELD by hand"
    if (home / "PAUSE").exists():
        return "PAUSE: paused"
    cfg = json.loads((home / "config.json").read_text())
    b = bridge()
    if b is None:
        return "COM8 is missing"
    if b != cfg["bridge"]:
        return "COM8 is not the bridge of the identity check"
    if not free():
        return "COM8 is busy"
    if hashlib.sha256((home / "matched" / LABEL / "sg_desk_device.bin").read_bytes()).hexdigest() != APP:
        return "the image in matched/ is not r175f"
    return None


def prepare(home, root):
    """The board's identity, and r175f on it (installed only if it is not). The board stays in its ROM loader."""
    if board(home, root, "verify", candidate=True):
        return None
    if not board(home, root, "verify"):
        return "the identity check failed: nothing was written"
    if not board(home, root, "install", candidate=True):
        return "the install failed"
    return None


def run(home, until, trial):
    import msvcrt
    lock = (home / "lock").open("a+")
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        say(home, "not started: a run is already going")
        return 2
    why = may_start(home)
    if why:
        say(home, f"not started: {why}")
        return 2
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)   # no sleep while this process runs
    finalize_left(home)
    name = f"{dt.datetime.now():%Y-%m-%d_%H%M}" + ("-trial" if trial else "")
    root = home / "nights" / name
    root.mkdir(parents=True)
    for f in ("protected-before.bin", "exits172.json"):
        shutil.copyfile(home / f, root / f)
    (root / "night.json").write_text(json.dumps({"label": LABEL, "app": APP, "trial": trial}))
    why = prepare(home, root)
    if why:
        say(home, f"not started: {why}")
        (root / "done").write_text(why)
        return 2
    n = Night(root, until, home, trial)
    n.st.update(bridge=json.loads((home / "config.json").read_text())["bridge"], run=name, runs=1)
    say(home, f"night {name} until {dt.datetime.fromtimestamp(until):%m-%d %H:%M}, pid {os.getpid()}")
    n.port = k.Port(root / "runs" / name, n.st["bridge"])
    n.log(f"--- night {name} pid {os.getpid()} until {dt.datetime.fromtimestamp(until)} trial {trial} case (c) done {n.c_done}")
    why = "the runner failed: see soak.log"
    try:
        why = n.night()
    finally:
        n.log(f"END: {why}")
        n.st["end"] = why
        n.save("ended")
        n.port.stop = True
        time.sleep(0.3)
        close(n.port)
        finalize(home, root, why)
        say(home, f"night {name} ended: {clean_text(why)}")
    return 0


# ---------------------------------------------------------------- what a night leaves

def facts(root):
    """Every case of a night judged again from its raw log."""
    if not (root / "cases.jsonl").exists():
        return []
    return s.load_cases(root)


def first_open(root, cs):
    """The first onion open of the night: when, and how long until it worked."""
    for m, f in cs:
        t = (root / "runs" / m["run"] / "device.uart").read_bytes()[m["log"][0]:m["log"][1]].decode("latin1")
        c = s.Case(t)
        start = (c.pos("tor_start") or [0])[0]
        o = s.open_facts(c, start, s.ready_facts(c, start)["ready_at"])
        if o and o.get("tries"):
            return f"{m['at'][-8:]} case {m['n']}: " + (f"worked after {o['until_works_s']} s" if o["works"] else "did not work")
    return "none"


def one_night(root, cs, why, meta):
    fs = [f for _, f in cs]
    verdicts = [f["verdict"] for f in fs]
    left = [f["left_bytes"] for f in fs if f.get("left_bytes") is not None]
    stops = [f["stop_ms"] for f in fs if f.get("stop_ms") is not None]
    bad = [f"{m['n']} {m['kind']}: {clean_text('; '.join(map(str, f['causes'])))}" for m, f in cs if f["verdict"] == "NOT CLEAN"]
    kinds = {kind: {v: sum(1 for m, f in cs if m["kind"] == kind and f["verdict"] == v) for v in ("CLEAN", "NOT CLEAN", "INVALID", "NOT DUE")} for kind in COUNTED}
    return {"name": root.name, "label": meta["label"], "app": meta["app"], "trial": meta["trial"], "cases": len(fs),
            "clean": verdicts.count("CLEAN"), "not_clean": verdicts.count("NOT CLEAN"), "invalid": verdicts.count("INVALID"), "not_due": verdicts.count("NOT DUE"),
            "reasons": bad, "slowest_stop": max(stops, default=None), "stops": stops, "peak": max([f.get("peak") or 0 for f in fs], default=0) or None,
            "refused": sum(f.get("refused") or 0 for f in fs), "escaped": sum(f.get("escaped") or 0 for f in fs),
            "left_start": left[0] if left else None, "left_end": left[-1] if left else None, "kinds": kinds, "end": clean_text(why),
            "open": first_open(root, cs), "held": "held" in why}


def night_table(root, cs, row):
    out = [f"# Night {root.name}{' (trial)' if row['trial'] else ''}, {row['label']}", "", f"End: {row['end']}. First onion open: {row['open']}.", "",
           "| Case | At | Kind | Load | Verdict | READY s | Stop ms | Left blocks | Left bytes | Internal free min | Internal at start | Open works s | Region peak | Refused | Escaped |",
           "| " + "--- | " * 15]
    for m, f in cs:
        o = (f.get("open") or {}).get("until_works_s")
        cell = lambda x: "-" if x in (None, [], "") else str(x)
        out.append("| " + " | ".join(map(cell, [m["n"], m["at"], m["kind"], int(bool(m.get("load"))), f["verdict"], f.get("ready_s"), f.get("stop_ms"), f.get("left_blocks"),
                                                    f.get("left_bytes"), f.get("internal_free_min"), f.get("internal_at_start"), o, f.get("peak"), f.get("refused"), f.get("escaped")])) + " |")
    out += ["", "Not clean, invalid or not due:"]
    out += [f"- {m['n']} {m['kind']}: {f['verdict']} {clean_text('; '.join(map(str, f['causes'])) or f.get('not_due', ''))}" for m, f in cs if f["verdict"] != "CLEAN"] or ["- none"]
    return "\n".join(out) + "\n"


def summary_md(nights):
    out = ["# Nightly soak on COM8", "", "Private. One row per night; totals per image, never mixed. Trials are listed and not counted.", "",
           "| Night | Image | Cases | Clean | Not clean | Invalid | Not due | Slowest stop ms | Region peak B | Refused | Escaped | Left bytes first / last wipe | First onion open | End |",
           "| " + "--- | " * 14]
    for n in nights:
        c = lambda x: "-" if x is None else str(x)
        out.append(f"| {n['name']}{' (trial)' if n['trial'] else ''} | {n['label']} | {n['cases']} | {n['clean']} | {n['not_clean']} | {n['invalid']} | {n['not_due']} | "
                   f"{c(n['slowest_stop'])} | {c(n['peak'])} | {n['refused']} | {n['escaped']} | {c(n['left_start'])} / {c(n['left_end'])} | {n['open']} | {n['end']} |")
    out += ["", "## Not clean, with the reason", ""]
    out += [f"- {n['name']}: {r}" for n in nights for r in n["reasons"]] or ["- none"]
    out += ["", "## Stop times (ms)", ""]
    out += [f"- {n['name']}: {', '.join(map(str, n['stops'])) or '-'}" for n in nights]
    out += ["", "## Totals per image (nights only, no trials)", "", "| Image | App SHA-256 | Nights | Kind | Clean | Not clean | Invalid | Not due |", "| " + "--- | " * 8]
    images = []
    for n in nights:
        if not n["trial"] and (n["label"], n["app"]) not in images:
            images.append((n["label"], n["app"]))
    for label, app in images:
        sel = [n for n in nights if not n["trial"] and (n["label"], n["app"]) == (label, app)]
        for kind in COUNTED:
            t = {v: sum(n["kinds"][kind][v] for n in sel) for v in ("CLEAN", "NOT CLEAN", "INVALID", "NOT DUE")}
            out.append(f"| {label} | {app[:12]} | {len(sel)} | {kind} | {t['CLEAN']} | {t['NOT CLEAN']} | {t['INVALID']} | {t['NOT DUE']} |")
    return "\n".join(out) + "\n"


def persist(home):
    p = home / "persist.json"
    return json.loads(p.read_text()) if p.exists() else {"c_done": None, "nights": []}


def finalize(home, root, why):
    """The night's row and table, the logs compressed, old nights without a fault removed. Safe to run again."""
    meta = json.loads((root / "night.json").read_text())
    cs = facts(root)
    row = one_night(root, cs, why, meta)
    (root / "night.md").write_text(night_table(root, cs, row), encoding="utf-8")
    d = persist(home)
    d["nights"] = [n for n in d["nights"] if n["name"] != row["name"]] + [row]
    st = json.loads((root / "state.json").read_text()) if (root / "state.json").exists() else {}
    if not meta["trial"]:
        d["block"] = max(d.get("block", 0), st.get("block", 0))
        if st.get("c_counted"):
            d["c_done"] = {"night": root.name, "verdict": st["c_counted"]}
    (home / "persist.json").write_text(json.dumps(d, indent=1))
    (home / "summary.md").write_text(summary_md(d["nights"]), encoding="utf-8")
    fault = row["held"] or row["not_clean"] or row["refused"] or row["escaped"] or why != "finished"
    if fault:
        (root / "FAULT").write_text("kept: a fault in this night\n")
    for f in list(root.rglob("*.uart")) + list(root.rglob("times.tsv")):
        with f.open("rb") as a, gzip.open(f.with_name(f.name + ".gz"), "wb", 6) as b:
            shutil.copyfileobj(a, b)
        try:
            f.unlink()
        except OSError:   # someone reads it: the copy is made, the original stays
            say(home, f"{root.name}: {f.name} is open elsewhere and stays uncompressed beside its copy")
    (root / "done").write_text(why)
    prune(home)


def prune(home):
    all_ = sorted(p for p in (home / "nights").iterdir() if p.is_dir())
    for p in all_[:-KEEP_NIGHTS]:
        if not (p / "FAULT").exists():
            shutil.rmtree(p)


def finalize_left(home):
    """A night that the PC cut (no `done`): its row is made now."""
    nights = home / "nights"
    nights.mkdir(exist_ok=True)
    for p in sorted(nights.iterdir()):
        if (p / "night.json").exists() and not (p / "done").exists():
            try:
                finalize(home, p, "cut: the run did not end by itself")
            except Exception as e:  # noqa: BLE001 - an unreadable night must not stop tonight
                say(home, f"the night {p.name} could not be read: {clean_text(e)}")


# ---------------------------------------------------------------- setup

def setup(home, old):
    old = Path(old)
    home.mkdir(parents=True, exist_ok=True)
    (home / "tool").mkdir(exist_ok=True)
    for f in TOOLS:
        shutil.copyfile(HERE / f, home / "tool" / f)
    for f in IMAGE:
        (home / "matched" / LABEL / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(old / "matched" / LABEL / f, home / "matched" / LABEL / f)
    for f in ("protected-before.bin", "exits172.json"):
        shutil.copyfile(old / f, home / f)
    cfg = json.loads((old / "app.json").read_text())
    shutil.copyfile(cfg["identity_log"], home / "identity.log")
    bridge = json.loads((old / "state.json").read_text())["bridge"]
    (home / "config.json").write_text(json.dumps({"identity_log": str(home / "identity.log"), "bridge": bridge}))
    (home / "nights").mkdir(exist_ok=True)
    print("PASS setup")


# ---------------------------------------------------------------- without a board

class Sim(Night):
    """The order over a night with rough durations; no board."""

    def __init__(self, begin, until, trial=False, c_done=False, left_out=True):
        self.now, self.log_, self.left_out = [begin], [], left_out
        self.root = self.home = Path(".")
        self.trial, self.until, self.hard, self.c_done = trial, until, until + HARD_AFTER, c_done
        self.st = {"case": 0, "block": 0, "cold": [], "full": [], "kept": [None, None], "boots": 1, "floor_boot": None, "caps": 0, "phase": ""}
        self.running, self.load, self.va = False, False, None
        self.sim_case = []

    def step_(self, kind, secs):
        t = self.now[0]
        self.log_.append((t, kind, self.load, self.running, self.pending()))
        self.now[0] += secs

    def log(self, text): pass
    def save(self, phase=None): pass
    def send(self, line): pass
    def recover(self, e): raise e
    def idle(self, x): self.now[0] += x
    def set_load(self, on): self.load = on
    def switch(self, load): self.load = load
    def status(self): self.va = int((self.now[0] - 1200) // 3600) * 3600
    def first_boot(self):
        self.status()
        self.running = True
        self.step_("warm", 90)

    def ensure_stopped(self):
        if self.running:
            self.running = False
            self.step_("stop", 40)

    def ensure_running(self):
        if not self.running:
            self.running = True
            self.status()
            self.step_("warm", 60)

    def cold(self, first=False):
        assert self.st["kept"][0] is None, "a cold start while the kept directory waits"
        self.st["cold"].append(self.now[0])
        self.status()
        self.step_("cold", 900)

    def cycle(self, streams):
        self.status()
        self.step_("cycle", 240)

    def refresh(self, full):
        if full:
            self.st["full"].append(self.now[0])
        self.status()
        self.step_("full" if full else "refresh", 700)

    def prep(self):
        self.st["cold"].append(self.now[0])
        self.st["kept"] = [None, None]
        self.status()
        if self.left_out:
            self.st["kept"][0], self.st["mend"] = self.va, True
        self.step_("prep", 850)
        return {"verdict": "CLEAN" if self.left_out else "INVALID", "left_out": 1000 if self.left_out else 0}

    def mend(self):
        self.st["mend"] = False
        self.step_("mend", 640)

    def gap(self):
        self.step_("gap", 650)
        return {"verdict": "CLEAN", "causes": []}

    def stop_and_wipe(self): pass

    def go_(self):
        real = y.utc, k.utc, z.utc
        y.utc = k.utc = z.utc = lambda: self.now[0]
        try:
            why = "finished"
            self.first_boot()
            self.ensure_stopped()
            self.case_c_prep()
            while not self.over() and self.left() >= CYCLE_LEFT:
                self.block()
            return why
        finally:
            y.utc, k.utc, z.utc = real


def sim_checks(begin, until, **kw):
    r = Sim(begin, until, **kw)
    r.go_()
    log = r.log_
    cold = [t for t, kind, *_ in log if kind in ("cold", "prep")]
    for i in range(len(cold)):
        assert sum(1 for t in cold if cold[i] <= t < cold[i] + 3600) <= 4, "five cold starts in an hour"
    full = [t for t, kind, *_ in log if kind == "full"]
    assert all(b - a >= 3600 for a, b in zip(full, full[1:])), "two full refreshes in an hour"
    assert all(t <= until - COLD_LEFT for t, kind, *_ in log if kind == "cold"), "a cold start too late"
    last = max(t for t, *_ in log)
    assert last < until + HARD_AFTER and r.now[0] < until + 15 * 60, "the night ends late"
    kinds = [kind for _, kind, *_ in log]
    return r, kinds


def selftest(p174, p176):
    for w in ("torstart", "torarenastop", "torupdatefull", "torupdate", "torsavenow", "sdkeep 0", "sdback 0", "torfloorstay on", "torfloorstay off", "torhold on",
              "sdformat16", "torcancelat 0", "torwipe", "torstatus", "torarena", "mem", "xopen 0 5223 60000 {o}", "xclose 8", "dispload on 3000 15000", "cpusample off", "clock"):
        k.ack_of(w)
    b = dt.datetime(2026, 12, 28, 23, 0).timestamp()
    u = dt.datetime(2026, 12, 29, 7, 0).timestamp()
    for name, kw in (("first night", {}), ("nothing missing at prep", {"left_out": False}), ("case (c) done", {"c_done": True})):
        r, kinds = sim_checks(b, u, **kw)
        n = {x: kinds.count(x) for x in sorted(set(kinds))}
        print(f"{name}: {n}, end {dt.datetime.fromtimestamp(r.now[0]):%H:%M}, blocks {r.st['block']}")
        if kw.get("c_done"):
            assert "prep" not in kinds and "gap" not in kinds
        elif kw.get("left_out") is False:
            assert kinds.count("prep") == 1 and "gap" not in kinds
        else:
            assert kinds.count("prep") == 1 and kinds.count("gap") == 1 and kinds.index("gap") > kinds.index("prep")
            gap_at = next(t for t, kind, *_ in r.log_ if kind == "gap")
            age = next(a for t, kind, _, _, a in r.log_ if kind == "gap")
            assert GAP_AGE[0] <= age <= GAP_AGE[1], (age, dt.datetime.fromtimestamp(gap_at))
    guards_selftest()
    keep_selftest()
    reader_selftest(Path(p174), Path(p176))
    print("PASS selftest")


def guards_selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        home = Path(d)
        (home / "matched" / LABEL).mkdir(parents=True)
        (home / "matched" / LABEL / "sg_desk_device.bin").write_bytes(b"x")
        (home / "config.json").write_text(json.dumps({"bridge": "abc", "identity_log": "none"}))
        yes, free = (lambda: "abc"), (lambda: True)
        assert may_start(home, lambda: None, free) == "COM8 is missing"
        assert "not the bridge" in may_start(home, lambda: "zzz", free)
        assert may_start(home, yes, lambda: False) == "COM8 is busy"
        assert "not r175f" in may_start(home, yes, free)
        (home / "PAUSE").touch()
        assert may_start(home, yes, free).startswith("PAUSE")
        (home / "HELD").touch()
        assert may_start(home, yes, free).startswith("HELD")
    made = ("abcdefghijklmnop234567.onion", ".".join(("10", "1", "2", "3")) + ":443", r"C:\Users\me\x", ":".join(["ab"] * 6))   # built here: no literal in the file
    assert clean_text("x " + " ".join(made)) == "x [onion] [address] [path] [mac]"
    print("PASS guards of a start")


def keep_selftest():
    """A night's end on files a real Port wrote: closed, compressed, the night in persist.json and summary.md."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        home = Path(d)
        root = home / "nights" / "x"
        (root / "runs" / "x").mkdir(parents=True)
        (root / "night.json").write_text(json.dumps({"label": LABEL, "app": APP, "trial": False}))
        (root / "state.json").write_text(json.dumps({"block": 3, "c_counted": "CLEAN"}))
        port = k.Port.__new__(k.Port)
        port.p, port.out, port.times = None, (root / "runs" / "x" / "device.uart").open("xb", buffering=0), (root / "runs" / "x" / "times.tsv").open("x")
        port.out.write(b"row\n")
        close(port)
        finalize(home, root, "finished")
        assert not list(root.rglob("*.uart")) and gzip.decompress((root / "runs" / "x" / "device.uart.gz").read_bytes()) == b"row\n"
        d_ = persist(home)
        assert d_["block"] == 3 and d_["c_done"]["verdict"] == "CLEAN" and (root / "done").exists() and (home / "summary.md").exists()
    print("PASS a night's end")


def reader_selftest(p174, p176):
    """Both runs judged again by the night's reader and compared with the verdicts their own runners wrote; the night's row made of each."""
    for root in (p174, p176):
        cs = s.load_cases(root)
        live = {r["n"]: r["verdict"] for r in (json.loads(x) for x in (root / "results.jsonl").read_text().splitlines())}
        diff = [(m["n"], m["kind"], live.get(m["n"]), f["verdict"], f["causes"]) for m, f in cs if live.get(m["n"]) != f["verdict"]]
        row = one_night(root, cs, "finished", {"label": "old", "app": "-", "trial": False})
        print(f"{root.name}: {len(cs)} cases, clean {row['clean']}, not clean {row['not_clean']}, invalid {row['invalid']}, not due {row['not_due']}, "
              f"slowest stop {row['slowest_stop']} ms, peak {row['peak']}, refused {row['refused']}, escaped {row['escaped']}; first open {row['open']}")
        print(f"  other verdict than the run's own: {len(diff)}")
        for d in diff:
            print("   ", d[0], d[1], d[2], "->", d[3], clean_text(d[4]))
        assert summary_md([row])


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "--selftest":
        selftest(a[2], a[3])
        sys.exit()
    home = Path(a[2]).resolve()
    if sys.stdout is None:   # pythonw, from the scheduled task
        sys.stdout = sys.stderr = (home / "stdout.log").open("a", buffering=1, encoding="utf-8")
    os.environ["PYTHONUTF8"] = "1"
    k.LABEL = LABEL
    if a[1] == "setup":
        setup(home, a[3])
    elif a[1] == "summary":
        (home / "summary.md").write_text(summary_md(persist(home)["nights"]), encoding="utf-8")
    elif a[1] == "run":
        trial = "--trial" in a
        now = dt.datetime.now()
        if "--until" in a:
            until = dt.datetime.fromisoformat(a[a.index("--until") + 1]).timestamp()
        else:
            end = now.replace(hour=END_HOUR, minute=0, second=0, microsecond=0)
            end += dt.timedelta(days=1) if now >= end else dt.timedelta()
            if (end - now).total_seconds() > 9 * 3600:
                say(home, "not started: more than 9 hours before 07:00, so this is no night (use --until)")
                sys.exit(2)
            until = end.timestamp()
        try:
            sys.exit(run(home, until, trial))
        except Exception:
            import traceback
            say(home, clean_text(traceback.format_exc().strip().splitlines()[-1]))
            traceback.print_exc()
            sys.exit(1)
    else:
        raise SystemExit(__doc__)
