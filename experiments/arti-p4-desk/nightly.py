"""#178 (LAB ONLY): the nightly soak on COM8, by itself. Host script only; what "clean" means is docs/engineering/174-definition.md with the
departures of docs/engineering/178-definition.md. Port, commands, faults and the kinds cold, refresh, cycle and stop are soak174.py's, the kept
directories series175.py's, the two kinds of case (c) and their reader series176.py's. New here: the night's order, the guards of the start,
HELD and PAUSE, the summary and the logs' keeping. No new console command, no new image. #179: case (c) is out of the nights (178-definition.md,
section of 2026-12-29); the reader still knows its two kinds, for the logs that have them. #182: a refused wipe is asked again, counted and no damage.

  python -B nightly.py setup HOME FROM176         once: the tools, the image r175f and the private inputs copied into HOME
  python -B nightly.py run HOME                   the night, until the next 07:00 (the scheduled task's command)
  python -B nightly.py run HOME --trial --until 2026-12-28T15:00 [--block 2] [--damage-row]     a short run by day, never counted
  python -B nightly.py summary HOME               summary.md written again from persist.json
  python -B nightly.py --selftest PRIVATE_174 PRIVATE_176 [NIGHT ...]     without a board: the order, the guards, the reader against both runs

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
REFRESH_WAIT_S = 80 * 60       # #179: a block that lacks only its refresh ends after this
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
    # #180: a row that cannot be used is skipped and counted; a case whose verdict could hang on it is not CLEAN.
    c = s.Case(text)
    f["skipped_rows"], lost = len(c.bad), c.lost()
    # What this kind of case does not read from its own text cannot be missed: a `stop` and a `refresh` compare no Guards there, and a
    # cold start proven by its phase rows (nothing stored) has no stored directory to be refused.
    unread = {"guards_same"} if kind in ("stop", "refresh") else set()
    if kind == "cold" and next((r.get("stored") for _, r in c.phases() if r["phase"] == "dir_consensus"), None) == 0:
        unread.add("dir_loaded")
    lost = [e for e in lost if e not in unread]
    if f["verdict"] in ("CLEAN", "NOT DUE"):
        if lost:
            f["verdict"], f["causes"] = "INVALID", [f"rows that could not be read: {', '.join(lost)}"]
        elif kind in ("cycle", "cold", "warm", "stop", "refresh") and not c.get("region"):
            f["verdict"], f["causes"] = "INVALID", ["no row of the region's figures"]
    if meta.get("runner_error"):
        f["also"], f["verdict"], f["causes"] = f["causes"], "INVALID", [meta["runner_error"]]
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
        if not trial:   # the blocks' rotation goes on from night to night, so that every kind of block comes up
            self.st["block"] = d.get("block", 0)

    # ---- #180, a trial only: one damaged row, put behind the serial port
    damage = False

    def from_start(self, at, timeout=60):
        found = super().from_start(at, timeout)
        if self.damage and self.trial and found is not None:
            self.damage = False
            row = b'SG82 {"event":"warmup","tries":"made-up","steps":{}}\n'
            with self.port.lock:   # as the reader thread does: into the kept bytes and the file
                self.port.buf += row
                self.port.out.write(row)
            self.log("trial: one damaged row fed in")
        return found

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
        colds, cycles, refresh, row, waited, only_refresh = 4, 5, True, 0, 0, None
        while (colds or cycles or refresh) and not self.over():
            if shutil.disk_usage(self.root).free < 2 << 30:
                raise End("less than 2 GiB free on the log's drive")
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
            if colds or cycles:
                only_refresh = None
            else:
                only_refresh = only_refresh or y.utc()
                if y.utc() - only_refresh > REFRESH_WAIT_S:
                    self.log(f"block {b} ends without its refresh")
                    break
            if refresh and self.due() and may_full and self.st.get("have_dir", True) and self.left() >= FRESH_LEFT:
                self.ensure_running()
                if self.running and self.due():
                    self.refresh(full)
                    refresh, row = False, 0
            elif colds and self.left() >= COLD_LEFT and self.cold_allowed() and not keep and not (row >= 2 and cycles > 2):
                self.ensure_stopped()
                if not self.running:
                    self.cold()
                    colds, row = colds - 1, row + 1
            elif cycles and self.st.get("have_dir", True) and self.left() >= CYCLE_LEFT:
                self.ensure_running()
                if self.running:
                    self.cycle(streams)
                    cycles, row = cycles - 1, 0
            elif colds and (len(self.st["cold"]) >= k.COLD_ALL or self.left() < COLD_LEFT):
                colds = 0
            elif self.left() < CYCLE_LEFT:
                break
            # #179: nothing of the block can be done now (a refresh not yet due, the next cold start not yet allowed): the time is used
            # within the limits, not waited away. These cases are ordinary ones and count like the others.
            elif self.left() >= COLD_LEFT and self.cold_allowed() and not keep:   # #180: a cold start before a filler cycle
                self.ensure_stopped()
                if not self.running:
                    self.cold()
            elif self.st.get("have_dir", True):
                self.ensure_running()
                if self.running:
                    self.cycle(streams)
            else:
                self.save("waiting for the next cold start allowed: there is no directory")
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


def run(home, until, trial, first_block=None, damage=False):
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
    if trial and first_block:   # a trial can begin at a block with load (2) or with streams (3)
        n.st["block"] = first_block - 1
    n.damage = damage
    n.st.update(bridge=json.loads((home / "config.json").read_text())["bridge"], run=name, runs=1)
    say(home, f"night {name} until {dt.datetime.fromtimestamp(until):%m-%d %H:%M}, pid {os.getpid()}")
    n.port = k.Port(root / "runs" / name, n.st["bridge"])
    n.log(f"--- night {name} pid {os.getpid()} until {dt.datetime.fromtimestamp(until)} trial {trial}")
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
        try:
            t = (root / "runs" / m["run"] / "device.uart").read_bytes()[m["log"][0]:m["log"][1]].decode("latin1")
            c = s.Case(t)
            start = (c.pos("tor_start") or [0])[0]
            o = s.open_facts(c, start, s.ready_facts(c, start)["ready_at"])
        except Exception:  # noqa: BLE001 - #180: that case is in the table as INVALID
            continue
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
            "wipe_refused": sum(f.get("wipe_refused") or 0 for f in fs), "refused": sum(f.get("refused") or 0 for f in fs), "escaped": sum(f.get("escaped") or 0 for f in fs),
            "left_start": left[0] if left else None, "left_end": left[-1] if left else None, "kinds": kinds, "end": clean_text(why),
            "open": first_open(root, cs), "held": "held" in why}


def night_table(root, cs, row):
    out = [f"# Night {root.name}{' (trial)' if row['trial'] else ''}, {row['label']}", "", f"End: {row['end']}. First onion open: {row['open']}.", "",
           "| Case | At | Kind | Load | Verdict | READY s | Stop ms | Left blocks | Left bytes | Internal free min | Internal at start | Open works s | Region peak | Refused | Escaped | Wipes refused |",
           "| " + "--- | " * 16]
    for m, f in cs:
        o = (f.get("open") or {}).get("until_works_s")
        cell = lambda x: "-" if x in (None, [], "") else str(x)
        out.append("| " + " | ".join(map(cell, [m["n"], m["at"], m["kind"], int(bool(m.get("load"))), f["verdict"], f.get("ready_s"), f.get("stop_ms"), f.get("left_blocks"),
                                                    f.get("left_bytes"), f.get("internal_free_min"), f.get("internal_at_start"), o, f.get("peak"), f.get("refused"), f.get("escaped"), f.get("wipe_refused")])) + " |")
    out += ["", "Not clean, invalid or not due:"]
    out += [f"- {m['n']} {m['kind']}: {f['verdict']} {clean_text('; '.join(map(str, f['causes'])) or f.get('not_due', ''))}" for m, f in cs if f["verdict"] != "CLEAN"] or ["- none"]
    out += ["", f"Rows that could not be used, skipped: {sum(f.get('skipped_rows') or 0 for _, f in cs)}."]
    return "\n".join(out) + "\n"


def summary_md(nights):
    out = ["# Nightly soak on COM8", "", "Private. One row per night; totals per image, never mixed. Trials are listed and not counted.", "",
           "| Night | Image | Cases | Clean | Not clean | Invalid | Not due | Slowest stop ms | Region peak B | Refused | Escaped | Wipes refused | Left bytes first / last wipe | First onion open | End |",
           "| " + "--- | " * 15]
    for n in nights:
        c = lambda x: "-" if x is None else str(x)
        out.append(f"| {n['name']}{' (trial)' if n['trial'] else ''} | {n['label']} | {n['cases']} | {n['clean']} | {n['not_clean']} | {n['invalid']} | {n['not_due']} | "
                   f"{c(n['slowest_stop'])} | {c(n['peak'])} | {n['refused']} | {n['escaped']} | {c(n.get('wipe_refused'))} | {c(n['left_start'])} / {c(n['left_end'])} | {n['open']} | {n['end']} |")
    out += ["", "## Not clean, with the reason", ""]
    out += [f"- {n['name']}: {r}" for n in nights for r in n["reasons"]] or ["- none"]
    notes = [f"- {n['name']}: {r}" for n in nights for r in n.get("notes", [])]   # a cause found later; no verdict and no total changes
    out += ["", "## Notes, written later", "", *notes] if notes else []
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
    return json.loads(p.read_text()) if p.exists() else {"nights": []}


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

    def __init__(self, begin, until, trial=False):
        self.now, self.log_, self.waited_s = [begin], [], 0
        self.root = self.home = Path(".")
        self.trial, self.until, self.hard = trial, until, until + HARD_AFTER
        self.st = {"case": 0, "block": 0, "cold": [], "full": [], "kept": [None, None], "boots": 1, "caps": 0, "phase": ""}
        self.running, self.load, self.va = False, False, None
        self.sim_case = []

    def step_(self, kind, secs):
        t = self.now[0]
        self.log_.append((t, kind, self.load, self.running))
        self.now[0] += secs

    def log(self, text): pass
    def save(self, phase=None): pass
    def send(self, line): pass
    def recover(self, e): raise e
    def idle(self, x):
        self.now[0] += x
        self.waited_s += x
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

    def stop_and_wipe(self): pass

    def go_(self):
        real = y.utc, k.utc, z.utc
        y.utc = k.utc = z.utc = lambda: self.now[0]
        try:
            why = "finished"
            self.first_boot()
            self.ensure_stopped()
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
    assert all(t <= until - COLD_LEFT + 60 for t, kind, *_ in log if kind == "cold"), "a cold start too late"   # the stop before it runs in between
    last = max(t for t, *_ in log)
    assert last < until + HARD_AFTER and r.now[0] < until + 15 * 60, "the night ends late"
    kinds = [kind for _, kind, *_ in log]
    return r, kinds


def selftest(p174, p176, nights=()):
    for w in ("torstart", "torarenastop", "torupdatefull", "torupdate", "torsavenow", "sdkeep 0", "sdback 0", "torfloorstay on", "torfloorstay off", "torhold on",
              "sdformat16", "torcancelat 0", "torwipe", "torstatus", "torarena", "mem", "xopen 0 5223 60000 {o}", "xclose 8", "dispload on 3000 15000", "cpusample off", "clock"):
        k.ack_of(w)
    b = dt.datetime(2026, 12, 28, 23, 0).timestamp()
    u = dt.datetime(2026, 12, 29, 7, 0).timestamp()
    for name, begin in (("from 23:00", b), ("a trial by day", u - 2 * 3600)):
        r, kinds = sim_checks(begin, u)
        n = {x: kinds.count(x) for x in sorted(set(kinds))}
        print(f"{name}: {n}, waited {r.waited_s / 60:.0f} minutes, end {dt.datetime.fromtimestamp(r.now[0]):%H:%M}, blocks {r.st['block']}")
        assert r.waited_s <= 5 * 60, "the night waits instead of running cases"
        assert r.until - begin < 7 * 3600 or n["cold"] >= 20, "fewer than 20 cold starts in a night"
    row_selftest()
    guards_selftest()
    keep_selftest()
    damaged_selftest()
    error_selftest()
    wipe_selftest()
    reader_selftest(Path(p174), Path(p176))
    nights_selftest(nights)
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
        (root / "state.json").write_text(json.dumps({"block": 3}))
        port = k.Port.__new__(k.Port)
        port.p, port.out, port.times = None, (root / "runs" / "x" / "device.uart").open("xb", buffering=0), (root / "runs" / "x" / "times.tsv").open("x")
        port.out.write(b"row\n")
        close(port)
        finalize(home, root, "finished")
        assert not list(root.rglob("*.uart")) and gzip.decompress((root / "runs" / "x" / "device.uart.gz").read_bytes()) == b"row\n"
        d_ = persist(home)
        assert d_["block"] == 3 and (root / "done").exists() and (home / "summary.md").exists()
    print("PASS a night's end")


def row_selftest():
    """Night 2026-12-28, case 69, with made-up rows: after the stop was asked for, the old session still prints its relay and "ready"
    rows; the new start's own rows come later. The waits of a start must end with the new start's, not with the old ones."""
    def row(event, **more):
        return ("SG1 " + json.dumps({"event": event, **more}, separators=(",", ":")) + "\n").encode()
    old = row("tor_stopping") + row("eta", phase="relay_connect") + row("phase", phase="ready", ms=1) + row("tor_stopped") + row("arena_restart")
    new = [row("tor_start"), row("phase", phase="dir_stored", ms=2), b"", row("tor_ready"), row("phase", phase="relay_connect", ms=3), row("phase", phase="ready", ms=4)]

    class Old:
        lost = False

        def __init__(self):
            self.buf, self.left = bytearray(old), list(new)

        def size(self): return len(self.buf)

        def part(self, a, b=None): return bytes(self.buf[a:b])

    for waiter in ("ready_and_open", "online"):
        r = z.Run.__new__(z.Run)
        r.port = Old()
        r.watch = lambda r=r: r.port.buf.extend(r.port.left.pop(0) if r.port.left else b"")   # a row arrives each time the runner looks
        r.nap, r.log = (lambda s, r=r: r.watch()), (lambda t: None)
        assert getattr(r, waiter)(0)
        assert b'"tor_ready"' in r.port.buf, f"{waiter} took an old session's row for the new start's"
    print("PASS only the new start's rows count")


def damaged_selftest():
    """#180: made-up cases, clean as they stand; then one kind of row at a time damaged, as text that no longer parses and as a row of
    another shape. Nothing raises; a row a verdict needs never leaves the case CLEAN; a row no verdict needs is skipped and counted."""
    def row(event, **more):
        return "SG1 " + json.dumps({"event": event, **more}, separators=(",", ":")) + "\n"

    def phase(name, ms, **more):
        return ("phase", row("phase", phase=name, ms=ms, **more))

    def one(event, **more):
        return (event, row(event, **more))

    guards = one("guards_same", in_use=1, loaded=1, primary=1)
    stop = [one("tor_stopping"), one("state_last", ok=True, since_stop=1), one("tor_stopped", rc=0, ms=1000),
            one("region_wipe", rc=0, intact=1, not_wiped=0, threads_alive=0, left_blocks=1, left_bytes=10)]
    ready = [one("tor_ready", since_start_ms=5000, res={"t_ms": 6000}), phase("relay_connect", 6000), phase("ready", 7000),
             one("stream_open", onion=True, purpose=0, iso="a", rc=0, ms=10, at=6500),
             one("warmup", tries=[{"attempt": 1, "rc": 0, "end": 6500, "ms": 10}]), guards,
             one("mem", internal=[200000, 100000]), one("torstatus", public={"leak_direct_tcp": 0, "leak_dns": 0, "leak_udp": 0})]
    region = one("region", tag="tick", refused=0, escaped=0, peak=1000)
    start = [one("tor_start"), phase("guards_load", 1000)]
    saved = one("dir_saved", saved={"newest_va": 3600, "ms": 5}, compact={"saved": {"ms": 5}}, res={"t_ms": 8000})
    cases = {"cycle": stop + [one("arena_restart")] + start + ready + [region],
             "cold": start + [one("dir_loaded", loaded={"slot": None, "rejected": []}), phase("dir_consensus", 2000, stored=0)] + ready + [saved, region] + stop}
    wrong = {"phase": {"ms": "x"}, "region": {"escaped": "x"}, "region_wipe": {"intact": "x"}, "tor_stopped": {"rc": "x"}, "state_last": {"ok": "x"},
             "guards_same": {"in_use": "x"}, "tor_ready": {"since_start_ms": "x"}, "dir_saved": {"saved": "x"}, "dir_loaded": {"loaded": "x"},
             "torstatus": {"public": "x"}, "warmup": {"tries": "x"}, "stream_open": {"rc": "x"}, "mem": {"internal": "x"}}
    not_needed = ("warmup", "stream_open", "mem")
    n = 0
    for kind, made in cases.items():
        meta = {"n": 1, "kind": kind, "load": False}
        after = guards[1]
        judged = lambda lines: s.judge(meta, "".join(lines), {"refused": 0, "escaped": 0}, after)[0]
        f = judged([x for _, x in made])
        assert f["verdict"] == "CLEAN" and f["skipped_rows"] == 0, (kind, f["verdict"], f["causes"])
        for event in sorted({e for e, _ in made} & set(wrong)):
            for how in ("cut", "shape"):
                lines = []
                for e, x in made:
                    if e != event:
                        lines.append(x)
                    elif how == "cut":
                        lines.append(x[:x.index('"', x.index(event)) + 1] + "\n")
                    else:
                        lines.append("SG1 " + json.dumps({**json.loads(x[4:]), **wrong[event]}, separators=(",", ":")) + "\n")
                f = judged(lines)
                n += 1
                if event == "tor_ready":   # the phase "relay_connect" says READY too: CLEAN with it, not without
                    assert f["verdict"] != "CLEAN" or f["ready_s"], (kind, how, f["causes"])
                    g = judged([x for x in lines if '"phase":"relay_connect"' not in x])
                    assert how == "shape" or kind == "cold" or g["verdict"] != "CLEAN", (kind, how, "READY lost altogether", g["causes"])   # "shape" keeps READY's time; a cold case's save row has one too
                elif event == "dir_loaded" and kind == "cold":   # the phase rows prove the cold start by themselves: without them, not CLEAN
                    g = judged([x for x in lines if '"phase":"dir_consensus"' not in x])
                    assert g["verdict"] != "CLEAN", (kind, how, "no proof left")
                elif event in not_needed:
                    assert f["verdict"] == "CLEAN", (kind, event, how, f["causes"])
                    assert how == "cut" or f["skipped_rows"] >= 1, (kind, event, "not counted")
                else:
                    assert f["verdict"] in ("INVALID", "NOT CLEAN"), (kind, event, how, f["verdict"])
    assert s.judge({"n": 1, "kind": "cycle", "runner_error": "fault of the runner: x"}, "", None)[0]["verdict"] == "INVALID"
    print(f"PASS damaged rows ({n} made-up cases)")


def error_selftest():
    """#180: a case whose own code raises is INVALID and Tor is stopped and wiped; the third in a row ends the night."""
    import tempfile

    class Silent:
        lost = False

        def size(self): return 0

        def part(self, a, b=None): return b""

    with tempfile.TemporaryDirectory() as d:
        r = k.Run.__new__(k.Run)
        r.root, r.port, r.load, r.fresh, r.before = Path(d), Silent(), False, False, None
        r.st = {"case": 0, "block": 1, "run": "x", "counts": {}}
        said, stops = [], []
        r.log, r.save, r.recover = said.append, (lambda phase=None: None), stops.append

        def broken():
            raise TypeError("a value that must not reach a table")

        for i in range(2):
            f = r.case("cycle", broken)
            assert f["verdict"] == "INVALID" and "TypeError in broken" in f["causes"][0] and "value" not in f["causes"][0]
        r.case("cycle", lambda: None)
        assert r.st["runner_errors"] == 0   # not in a row
        for i in range(3):
            try:
                r.case("cycle", broken)
                assert i < 2
            except End:
                assert i == 2
        assert len(stops) == 5 and all(isinstance(x, Bad) for x in stops)
    print("PASS a case that raises")


def wipe_selftest():
    """#182, made-up rows: what the reader makes of a refused wipe, and the runner's second try."""
    def wiped(rc, intact, **more):
        ran = rc == 0 or intact is not None
        return "SG131 " + json.dumps({"event": "region_wipe", "tag": "ask", "rc": rc, "intact": intact or 0, "not_wiped": 0, "threads_alive": 0, "left_blocks": 5 if ran else 0,
                                      "left_bytes": 50 if ran else 0, **more}, separators=(",", ":")) + "\n"
    no, good, bad = wiped(259, None, why="call", waited_ms=500), wiped(0, 1, why="", waited_ms=0), wiped(-1, 0)
    head = "".join("SG1 " + json.dumps(r, separators=(",", ":")) + "\n" for r in (
        {"event": "tor_stopping"}, {"event": "state_last", "ok": True, "since_stop": 1}, {"event": "tor_stopped", "rc": 0, "ms": 1000}, {"event": "region", "tag": "x", "refused": 0, "escaped": 0}))
    judged = lambda *w: s.judge({"n": 1, "kind": "stop", "load": False}, head + "".join(w), {"refused": 0, "escaped": 0})[0]
    f = judged(good)
    assert (f["verdict"], f["wipe_refused"], f["integrity"]) == ("CLEAN", 0, []), f["causes"]
    f = judged(no, no, good)
    assert (f["verdict"], f["wipe_refused"], f["integrity"], f["left_bytes"]) == ("CLEAN", 2, [], 50), f["causes"]
    f = judged(no, no)
    assert (f["verdict"], f["integrity"], f["left_bytes"]) == ("NOT CLEAN", [], None) and f["causes"] == ["the wipe was refused 2 times and never ran (call)"], f["causes"]
    for rows in ((bad,), (no, bad)):   # a wipe that ran and found damage: this alone holds the board (Night.case)
        f = judged(*rows)
        assert f["verdict"] == "NOT CLEAN" and f["integrity"] == ["wipe not intact"], f["causes"]

    class Port:
        def __init__(self): self.buf = b""

        def size(self): return len(self.buf)

        def part(self, a, b=None): return self.buf[a:b]

    def tries(answers):
        """The runner's own wipe() against a board that answers so; its clock runs with its waits. Returns (refusals, commands, seconds)."""
        r = k.Run.__new__(k.Run)
        r.port, now, sent, left = Port(), [0.0], [], list(answers)
        r.log = lambda t: None

        def nap(sec): now[0] += sec

        def send(line):
            at = r.port.size()
            sent.append(line)
            now[0] += 0.3
            if line == "torwipe":
                r.port.buf += (left.pop(0) if len(left) > 1 else left[0]).encode()
            return at
        r.nap, r.send, real = nap, send, k.time
        k.time = type("Clock", (), {"monotonic": staticmethod(lambda: now[0]), "sleep": staticmethod(nap)})
        try:
            return r.wipe(), sent, now[0]
        finally:
            k.time = real
    old = wiped(259, None)   # a row of r175f: no reason, no "torstopped" there
    assert tries([good])[:2] == (0, ["torwipe"])
    assert tries([no, no, good])[:2] == (2, ["torwipe", "torstopped"] * 2 + ["torwipe"])
    assert tries([old, good])[:2] == (1, ["torwipe"] * 2)
    assert tries([bad])[:2] == (0, ["torwipe"])
    for row in (no, old):
        n, sent, sec = tries([row])
        assert n >= 4 and k.WIPE_AGAIN_S <= sec <= k.WIPE_AGAIN_S + 1.5 and sent[-1] == "torwipe", (n, sec)
    print("PASS refused wipes")


def nights_selftest(nights):
    """#180: nights judged again by this reader give the verdicts they have."""
    for root in map(Path, nights):
        live = {r["n"]: r["verdict"] for r in (json.loads(x) for x in (root / "results.jsonl").read_text().splitlines())}
        cs = load_unpacked(root)
        diff = [(m["n"], m["kind"], live.get(m["n"]), f["verdict"], clean_text(f["causes"])) for m, f in cs if live.get(m["n"]) != f["verdict"]]
        print(f"{root.name}: {len(cs)} cases, rows skipped {sum(f.get('skipped_rows') or 0 for _, f in cs)}, other verdict: {diff}")
        assert not diff


def load_unpacked(root):
    """s.load_cases on a finished night, whose logs are compressed."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        t = Path(d)
        shutil.copyfile(root / "cases.jsonl", t / "cases.jsonl")
        for f in (root / "runs").rglob("device.uart*"):
            out = t / "runs" / f.parent.name / "device.uart"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(gzip.decompress(f.read_bytes()) if f.suffix == ".gz" else f.read_bytes())
        return s.load_cases(t)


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
        selftest(a[2], a[3], a[4:])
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
            sys.exit(run(home, until, trial, int(a[a.index("--block") + 1]) if "--block" in a else None, "--damage-row" in a))
        except Exception:
            import traceback
            say(home, clean_text(traceback.format_exc().strip().splitlines()[-1]))
            traceback.print_exc()
            sys.exit(1)
    else:
        raise SystemExit(__doc__)
