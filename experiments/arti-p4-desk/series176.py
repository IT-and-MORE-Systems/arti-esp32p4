"""#176 (LAB ONLY): the night run on image r175f, by itself. Host script only; the plan, fixed before the first case, is docs/engineering/176-plan.md.
The port, the acknowledgements, the state file and the faults are soak174.py's, the kept directories series175.py's. New here: four kinds.

  limit   a cold start under load, a full refresh asked for right after READY: it waits its 300 s while the start's save still runs, and goes on
  online  a start under load, stopped with the relay online        moment  a start under load, stopped at a drawn moment
  prep    a cold start under load whose save is forced at READY, so that the stored directory lacks microdescriptors
  gap     a start under load from that directory when its replacement is due        start  a start with the hold and a refresh due at once

  python -B series176.py PRIVATE --until TIME [--hard TIME]   the run (no long case begins after TIME; at --hard Tor is stopped whatever runs)
  python -B series176.py PRIVATE --sum [--cases]              judged again from the raw logs, and the decision of the plan
  python -B series176.py --selftest PRIVATE_175               without a board: the order, and the reader against #175's cases
  python -B series176.py --draw FILE                          the order of the 60 stops and the 20 moments (once, before the run)

PRIVATE: as series175.py's (image.json, state.json with the bridge of the identity check)."""
import datetime as dt
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import series175 as z  # noqa: E402
import soak174 as k  # noqa: E402
import sum174 as s  # noqa: E402
from soak174 import E, READY, Bad, End, Lost, Reset  # noqa: E402

utc = time.time
k.ACK.append(("torsavenow", E("dir_save_asked"), 60))
DRAW = HERE / "moments176.json"
START_MS = 160_000            # a loaded start until the relay is online (r175f: READY 116 to 135 s, online 34 to 50 s after it)
OWN_CACHE_B = 700_000         # the decoder of a refresh with its own 512 KiB cache holds 0.61 MB; with the start's 2 MiB 1.1 to 2.1 MB
LIMIT_S = 300
COLD_MAX = 6
PEAK = 8_000_000
WINDOW = (3.5, 6.5)           # minutes: the cold start gets the hour before's directory, its refresh at about minute 19 the new one
STOPS_TODAY, STOPS, WANT, SLOWEST = (23, 26), 60, 78, 3000
GAP_AGE = (150, 161.5)        # minutes: most likely due by then, not yet urgent (170) when it is loaded
COPY_AGE = (80, 150)


class Late(Bad):
    """The hard end of the run."""


# ---------------------------------------------------------------- the reader

def judge(meta, text, before=None, after_text="", _base=z.judge):
    kind = meta["kind"]
    if kind not in ("limit", "online", "moment", "prep", "gap", "warm", "stop"):
        f, now = _base(meta, text, before, after_text)
        return tidy(f, s.Case(text)), now
    c = s.Case(text)
    out, counters = s.common(c, before)
    bad, invalid = [], list(meta.get("invalid", []))
    out["integrity"], out["unread"] = s.integrity(c), c.unread
    if s.PANIC.search(text) or meta.get("unexpected_boot"):
        bad.append("panic or reset")
    for w in ("refused", "escaped"):
        if out[w]:
            bad.append(f"{out[w]} {w}")
    if out["blocked"]:
        bad.append(f"BLOCKED {out['blocked']}")
    if any(out["leaks"][i] for i in range(3)):
        bad.append(f"leak counters {out['leaks']}")
    begin = (c.pos("tor_start") or [0])[0] if kind != "stop" else 0
    if kind != "stop":   # rows from before the start belong to the session before
        out["peak"] = max([r.get("peak", 0) for p, r in c.by.get("region", []) if p >= begin] or [0]) or None
    if out["peak"] and out["peak"] >= PEAK:
        bad.append(f"region peak {out['peak']}")
    if kind != "stop":
        rd = s.ready_facts(c, begin)
        ready = rd["ready_at"]
        out["ready_s"] = rd["ready_s"]
        g = c.first("guards_same", begin)
        out["guards"] = [g.get(x) for x in ("loaded", "in_use", "primary")] if g else None
        if g and 0 in out["guards"]:
            bad.append(f"Guards not the same {out['guards']}")
        if ready:
            on = next((r["ms"] for _, r in c.phases(begin) if r["ms"] >= ready and r["phase"] in ("ready", "dir_update")), None)
            out["online_s"] = round((on - ready) / 1000, 1) if on else None
        elif kind != "moment":
            bad.append("no READY")
    if kind == "online" and ready and out["online_s"] is None:
        invalid.append("the relay was not online when the stop came")
    if kind == "moment":
        if not c.pos("tor_start") and '"event":"tor_start"' not in text:
            invalid.append("no start before the stop")
        out["phase"] = ([r["phase"] for _, r in c.phases(begin) if r["phase"] != "off"] or [None])[-1]
    f = s.stop_facts(c)
    out.update(f or {})
    # Later than 2 s is counted over all stops, not here; the limit of one stop is 3 s.
    causes = s.stop_causes(f, True)
    if not f and kind in ("online", "moment", "stop"):
        invalid.append("no row of the stop")
    elif f or kind != "warm":   # the first boot's start is stopped in a case of its own
        bad += causes
    saves = [(r["saved"]["newest_va"], (r.get("res") or {}).get("t_ms"), (r["saved"].get("ms") or 0) + (r["compact"]["saved"].get("ms") or 0)) for r in c.get("dir_saved", begin) if s.saved_ok(r)]
    asked = c.first("dir_update_asked", begin)
    if kind == "limit" and ready:
        out["asked_after_ready_s"] = round((asked["ms"] - ready) / 1000, 1) if asked else None
        w = c.first("start_work_released", begin)
        x = re.findall(r'"refresh_held":\[(\d+),(\d+),(\d+)\]', text[begin:])   # also of a row that another line was printed into
        out["held"] = (w or {}).get("refresh_held") or ([int(v) for v in x[-1]] if x else None)
        out["save1_end_after_ready_s"] = round((saves[0][1] - ready) / 1000) if saves and saves[0][1] else None
        caps = meta.get("caps_before", 0)
        if not asked:
            invalid.append("no refresh was asked for")
        elif not out["held"] or out["held"][2] <= caps or out["held"][1] < LIMIT_S * 1000:
            invalid.append(f"the refresh did not go on by the limit of {LIMIT_S} s: {out['held']}")
        elif not saves or saves[0][1] is None or saves[0][1] < asked["ms"] + LIMIT_S * 1000:
            invalid.append("the start's save was over before the limit")
        else:
            p0 = [p for p, r in c.by.get("dir_update_asked", [])][0]
            body = [r["ms"] for p, r in c.by.get("dir_body", []) if p > p0 and r.get("kind") == 0]
            out["body_after_ready_s"] = round((body[0] - ready) / 1000) if body else None
            live = [r["live_b"] for p, r in c.by.get("act", []) if p > p0 and r.get("act") == "decode"]
            out["decoder_live_b"] = max(live, default=None)
            newer = [v for v in saves if body and v[1] and v[1] - v[2] > body[0]]   # begun after the body came (the first save's row may be unreadable)
            ans = [[r["status"], r.get("newer_s")] for p, r in c.by.get("cons_answer", []) if p > p0]
            out["answers"] = ans[:12]
            if not body:
                invalid.append("no consensus body after the limit")
            elif not any(a[1] and a[1] > 0 for a in ans):
                out["not_due"] = "the caches had no newer directory"
            else:
                if (out["decoder_live_b"] or 0) < 100_000:
                    invalid.append("no memory row while the refresh was decoded")
                elif out["decoder_live_b"] > OWN_CACHE_B:
                    bad.append(f"the refresh was decoded with the start's cache ({out['decoder_live_b']} B live)")
                if newer and newer[0][1]:
                    out["save2_ms"] = newer[0][2]
                    out["saved_after_refresh_s"] = round((newer[0][1] - body[0]) / 1000)
                    if out["saved_after_refresh_s"] > z.SAVE_S:
                        bad.append(f"saved {out['saved_after_refresh_s']} s after the refresh")
                else:
                    bad.append("the newer directory was not saved")
    if kind == "prep" and ready:
        r = c.first("dir_saved", begin)
        out["forced"] = (r or {}).get("forced")
        out["left_out"] = ((r or {}).get("saved") or {}).get("left_out")
        out["microdescs"] = (((r or {}).get("saved") or {}).get("summary") or {}).get("microdescs")
        if not saves:
            bad.append("save not complete")
    if kind == "gap":
        m = re.search(r'"event":"dir_loaded".{0,600}?"newest_va":(\d+)', text[begin:], re.S)
        out["loaded_va"] = int(m[1]) if m else None
        x = re.search(r'"missing_after":(\d+)', text[begin:])
        out["missing"] = int(x[1]) if x else None
        out["due_row"] = text.count("is due for its replacement; what it lacks is not fetched any more")
        out["hold"] = [[r["end"], r.get("waited_ms")] for r in c.get("refresh_hold", begin) if r.get("end")]
        out["work"] = (c.first("start_work_released", begin) or {}).get("refresh_held")
        out["tls_failed"] = len(z.TLS.findall(text[(c.pos("tor_ready") or [begin])[0]:]))
        st = c.first("first_connection", begin)
        body = [r["ms"] for r in c.get("dir_body", begin) if r.get("kind") == 0]
        out["stands_s"] = round(st["after_ready_ms"] / 1000, 1) if st else None
        out["body_after_ready_s"] = round((body[0] - ready) / 1000, 1) if body and ready else None
        if m and int(m[1]) != meta["kept_va"]:
            invalid.append("another directory was loaded than the kept one")
        elif not out["due_row"]:
            invalid.append(f"not due yet, or nothing was missing ({out['missing']})")
        elif body and ready and not (st and out["body_after_ready_s"] >= out["stands_s"]) and not any(h[0] == "limit" for h in out["hold"]):
            bad.append("the refresh began before the first connection stood")
        if out["tls_failed"]:
            bad.append(f"{out['tls_failed']} broken handshakes with the hold")
    out["verdict"] = "INVALID" if invalid else "NOT CLEAN" if bad else "NOT DUE" if out.get("not_due") else "CLEAN"
    out["causes"] = invalid or bad
    if invalid and bad:
        out["also"] = bad
    return tidy(out, c), counters


def tidy(f, c):
    """A refused stored directory is a cause; only a damaged heap or wipe counts as a board fault. The steps of a stop later than 2 s are kept."""
    keep = [x for x in f.get("integrity", []) if x in ("heap corruption", "wipe not intact")]
    rest = [x for x in f.get("integrity", []) if x not in keep]
    f["integrity"] = keep
    if rest + keep and f["verdict"] in ("CLEAN", "NOT CLEAN", "NOT DUE"):
        f["verdict"], f["causes"] = "NOT CLEAN", list(f["causes"]) + rest + keep
    if (f.get("stop_ms") or 0) > 2000:
        a, b = c.get("tor_stop"), c.get("tor_stopped")
        f["slow_stop"] = {"tor_stop_ms": a[-1].get("ms"), "steps": a[-1].get("steps"), "ran_at_stop": a[-1].get("ran_at_stop")} if a else {}
        if b:
            f["slow_stop"].update({x: b[-1].get(x) for x in ("after_stop_return_ms", "seen", "polls", "running", "tasks_only")})
    return f


s.judge = judge


# ---------------------------------------------------------------- the runner

class Run(z.Run):
    def __init__(self, root, until, hard):
        super().__init__(root, until)
        self.hard, self.ending = hard, False
        self.st.setdefault("caps", 0)
        if "limit" not in self.plan:
            d = json.loads(DRAW.read_text())
            self.plan = {"limit": 3, "stops": d["stops"], "prep": 1, "gap": 1}
            self.keep_plan()

    # ---- time and rows
    def watch(self):
        super().watch()
        if self.hard and not self.ending and utc() >= self.hard:
            self.ending = True
            raise Late("the hard end of the run")

    def case(self, kind, body, **meta):
        f = super().case(kind, body, **meta)
        t = self.port.part(*self.meta["log"]).decode("latin1")
        for x in re.findall(r'"refresh_held":\[\d+,\d+,(\d+)\]', t)[-1:]:
            self.st["caps"] = int(x)
        if self.meta.get("fresh_boot") and not re.search(r'"refresh_held"', t):
            self.st["caps"] = 0
        if f.get("refused") or f.get("escaped"):
            n = self.st["refusals"] = self.st.get("refusals", 0) + 1
            (self.root / f"refused-{n}.uart").write_bytes(self.port.part(*self.meta["log"]))
            self.log(f"refused blocks: the log of this case is in refused-{n}.uart")
        self.save()
        return f

    # ---- pieces
    def begin(self, hold=True):
        self.send("torfloorstay on")
        self.send("torhold on" if hold else "torhold off")

    def format(self):
        r = self.whole_row(self.send("sdformat16"), "sdformat")
        if r and (r[-1].get("card_rc") or r[-1].get("fatfs_rc")):
            raise Bad("the card was not formatted")
        self.st["card_va"], self.st["kept"] = None, [None, None]
        self.nap(3)
        self.st["cold"].append(utc())
        self.save()

    def relay(self, at):
        """The relay online after READY; False after 10 minutes."""
        return self.online(at) and any(r["phase"] in ("ready", "dir_update") for _, r in s.Case(self.port.part(at).decode("latin1")).phases())

    # ---- the kinds
    def limit(self):
        def body():
            self.begin()
            self.format()
            at = self.send("torstart")
            self.running = True
            if not self.wait(READY, 700, at):
                raise Bad("no READY within 700 s")
            self.send("torupdatefull")
            self.st["full"].append(utc())
            self.save()
            end, seen = time.monotonic() + 1700, None
            while time.monotonic() < end:
                good = [r["saved"]["newest_va"] for r in self.rx(at, "dir_saved") if s.saved_ok(r)]
                if len(good) >= 2 and good[-1] > good[0]:
                    break
                a = self.rx(at, "cons_answer")
                late = [r for r in a if r.get("newer_s") and r["newer_s"] > 0]
                released = self.rx(at, "start_work_released")
                if released and len(a) > 1 and seen is None:
                    seen = time.monotonic()
                if seen and not late and time.monotonic() - seen > 600:
                    break   # answered, and nothing newer
                self.nap(4)
            self.nap(2)
            self.status()
            self.figures()
            self.stop_and_wipe()
        return self.case("limit", body, caps_before=0 if self.fresh else self.st["caps"])

    def online_stop(self):
        def body():
            self.begin()
            at = self.send("torstart")
            self.running = True
            if not self.relay(at):
                raise Bad("the relay was not online")
            self.nap(6)
            self.status()
            self.stop_and_wipe()
        return self.case("online", body)

    def moment_stop(self, ms):
        def body():
            self.begin()
            self.send("torstart")
            t0 = time.monotonic()
            self.running = True
            self.nap(max(0, ms / 1000 - (time.monotonic() - t0)))
            self.stop_and_wipe()
        return self.case("moment", body, moment_ms=ms)

    def prep(self):
        def body():
            self.begin()
            self.format()
            self.send("torsavenow")   # kept until the save thread begins, at READY
            at = self.send("torstart")
            self.running = True
            if not self.wait(READY, 700, at):
                raise Bad("no READY within 700 s")
            self.wait(E("dir_saved"), 1200, at)
            self.nap(2)
            self.note_card(at)
            self.status()
            self.figures()
            self.stop_and_wipe()
        f = self.case("prep", body)
        va = self.st.get("card_va")
        if f["verdict"] == "CLEAN" and va:
            r = self.whole_row(self.send("sdkeep 0"), "sdkeep")
            if r and r[-1].get("ok"):
                self.st["kept"][0], self.st["mend"] = va, True
                self.log(f"the directory with {f.get('microdescs')} microdescriptors ({f.get('left_out')} left out) is kept in 0: {dt.datetime.fromtimestamp(va):%H:%M}")
                self.save()
        return f

    def mend(self):
        """The card gets a whole directory again: the stops shall not begin with the incomplete one."""
        def body():
            self.begin()
            at = self.send("torstart")
            self.running = True
            if self.relay(at) and self.wait(E("start_work_released"), 900, at):
                self.send("torsavenow")
                self.wait(E("dir_saved"), 900, at)
                self.nap(2)
            self.status()
            self.figures()
            self.stop_and_wipe()
        f = self.case("warm", body, mend=True)
        self.st["mend"] = False
        return f

    def gap(self):
        def body():
            self.back()
            self.begin()
            at = self.send("torstart")
            self.running = True
            if self.relay(at):
                self.saved(at, self.meta["kept_va"])
            self.note_card(at)
            self.status()
            self.figures()
            self.stop_and_wipe()
        return self.case("gap", body, place=0, kept_va=self.st["kept"][0])

    def hold_start(self, place):
        """`place`: 1, the copy; None, the directory on the card as it is."""
        def body():
            if place is not None:
                self.back()
            self.begin()
            self.send("tordue")
            at = self.send("torstart")
            self.running = True
            if self.online(at):
                self.saved(at, self.meta["kept_va"])
            self.note_card(at)
            self.status()
            self.figures()
            self.stop_and_wipe()
        va = self.st["kept"][1] if place else self.st["card_va"]
        return self.case("start", body, hold=True, place=place, kept_va=va)

    # ---- the order
    def age(self, va):
        return (utc() - va) / 60 if va else None

    def to_window(self):
        """Minutes to the next window for `limit` (0: now)."""
        m = utc() % 3600 / 60
        return 0 if WINDOW[0] <= m < WINDOW[1] else (WINDOW[0] - m) % 60

    def full_ok(self):
        """The next full refresh is asked about 6.5 minutes after its cold start began: an hour after the last one."""
        return not self.st["full"] or utc() + 350 - self.st["full"][-1] >= 3600

    def copy(self):
        """Place 1 always holds the youngest directory that is not on its way to be too old."""
        have, kept = self.st.get("card_va"), self.st["kept"]
        if have and not self.st.get("mend") and (not kept[1] or self.age(kept[1]) >= COPY_AGE[1]) and (not kept[1] or have > kept[1]):
            r = self.whole_row(self.send("sdkeep 1"), "sdkeep")
            if r and r[-1].get("ok"):
                kept[1] = have
                self.log(f"kept in 1: the directory of {dt.datetime.fromtimestamp(have):%H:%M}")
            self.save()

    def choose(self):
        """What comes next: (kind, argument). By the plan's order; long cases only if they do not run into a time that is fixed."""
        p, st = self.plan, self.st
        colds = COLD_MAX - len(st["cold"])
        if st.get("mend"):
            return "mend", None
        want_limit = p["limit"] > 0 and colds > 0 and (self.until - utc()) / 60 > 25
        free = 999.0   # minutes until something with a fixed time
        if want_limit and not st["cold"] and self.to_window():
            return "wait", None   # these come first
        if want_limit:
            w = self.to_window()
            if w == 0:
                if self.full_ok():
                    return "limit", None
                w = WINDOW[1] - utc() % 3600 / 60 if utc() + 350 + (WINDOW[1] * 60 - utc() % 3600) - st["full"][-1] >= 3600 else 60
                if w < 3:
                    return "wait", None
            free = min(free, w)
        gap_va = st["kept"][0]
        if p["gap"] and gap_va:
            a = self.age(gap_va)
            if GAP_AGE[0] <= a <= GAP_AGE[1]:
                return "gap", None
            if a < GAP_AGE[0]:
                free = min(free, GAP_AGE[0] - a)
        if not want_limit and p["prep"] and p["gap"] and not gap_va and colds > 0 and (self.until - utc()) / 60 > 190:
            return "prep", None
        long_ok = free > 14 and not self.over()
        card = self.age(st.get("card_va"))
        if card is None or card >= 135:   # it would be past its end soon: a start that saves a newer one
            if long_ok:
                # Near its end or past it a directory is replaced at once, without the hold: not a case for the hold.
                return ("start", None) if card is not None and card < 160 else ("warm", None)
        if p["stops"] and free > 5:
            x = p["stops"][0]
            return ("online", None) if x == "online" else ("moment", x)
        if p["stops"] and p["stops"][0] != "online" and free > 3.5:
            return "moment", p["stops"][0]
        if not p["stops"] and long_ok:
            one = self.age(st["kept"][1])
            if one is not None and COPY_AGE[0] <= one < COPY_AGE[1]:
                return "start", 1
            if card is not None and card >= COPY_AGE[0]:
                return "start", None
        return "wait", None

    def step(self):
        if self.over() and (not self.plan["stops"] or utc() > self.until + 900):
            return False
        if shutil.disk_usage(self.root).free < 2 << 30:
            raise End("less than 2 GiB free on the log's drive")
        if self.running:
            self.stopped()   # the first start's: before the load is on, not one of the 60
        if self.load is not True:
            self.set_load(True)
        if self.plan["limit"] == 0 or len(self.st["cold"]) >= COLD_MAX:
            self.copy()
        kind, x = self.choose()
        if kind == "wait":
            if self.st["phase"] != "waiting":
                self.log("waiting")
            self.save("waiting")
            self.idle(10)
            return True
        f = {"limit": self.limit, "online": self.online_stop, "prep": self.prep, "gap": self.gap, "warm": self.warm_card, "mend": self.mend}.get(kind)
        f = f() if f else self.moment_stop(x) if kind == "moment" else self.hold_start(x)
        counted = f["verdict"] in ("CLEAN", "NOT CLEAN")
        if kind == "limit" and counted:
            self.plan["limit"] -= 1
        elif kind in ("online", "moment") and counted:
            self.plan["stops"] = self.plan["stops"][1:]
        elif kind == "prep":
            self.plan["prep"] = 0 if counted and self.st["kept"][0] else self.plan["prep"]
        elif kind == "gap" and counted:
            self.plan["gap"], self.st["kept"][0] = 0, None
        self.keep_plan()
        self.save()
        return True

    def warm_card(self):
        """What the card holds is not known: a start that shows it (and saves a newer one if it is due)."""
        def body():
            self.begin()
            at = self.send("torstart")
            self.running = True
            if self.relay(at):
                self.saved(at, self.st.get("card_va") or 0)
            self.note_card(at)
            self.status()
            self.figures()
            self.stop_and_wipe()
        return self.case("warm", body)

    def main(self):
        """series175.py's, and at the end Tor is stopped and wiped whatever ended the run."""
        super().main()


# ---------------------------------------------------------------- the decision

def breach(m, f):
    """What point 2 of the decision names, in any case, counted or not; other causes (a broken handshake, a late save) stay causes of that case only."""
    x = [w for w in ("refused", "escaped") if f.get(w)]
    if (f.get("peak") or 0) >= PEAK:
        x.append("peak")
    if f.get("blocked"):
        x.append(f"BLOCKED {f['blocked']}")
    if f.get("integrity") or any("panic" in c for c in f["causes"] + (f.get("also") or [])):
        x.append("panic or damage")
    if any(f.get("leaks") or []):
        x.append("leak counters")
    if 0 in (f.get("guards") or []):
        x.append("Guards")
    if f.get("stop_ms") is not None and (f.get("state_ok") is not True or f.get("wipe_rc") != 0 or f.get("intact") not in (1, True) or f.get("not_wiped") != 0 or f.get("threads_alive")):
        x.append("last write or wipe")
    return x


def total(root, show):
    cs = s.load_cases(root)
    done = lambda f: f["verdict"] in ("CLEAN", "NOT CLEAN")
    stops = [(m, f) for m, f in cs if m["kind"] in ("online", "moment") and done(f)]
    fast = sum(f["stop_ms"] <= 2000 for _, f in stops)
    slow = max((f["stop_ms"] for _, f in stops), default=0)
    print("| Kind | CLEAN | NOT CLEAN | NOT DUE | INVALID |\n| --- | --- | --- | --- | --- |")
    for kind in ("limit", "online", "moment", "prep", "gap", "start", "warm", "stop"):
        v = [f["verdict"] for m, f in cs if m["kind"] == kind]
        if v:
            print(f"| {kind} | " + " | ".join(str(v.count(x)) for x in ("CLEAN", "NOT CLEAN", "NOT DUE", "INVALID")) + " |")
    for kind in ("online", "moment"):
        v = [f["stop_ms"] for m, f in stops if m["kind"] == kind]
        if v:
            print(f"stops, {kind}: {len(v)}, within 2 s {sum(x <= 2000 for x in v)}, slowest {max(v)} ms")
    n, d = STOPS_TODAY[0] + fast, STOPS_TODAY[1] + len(stops)
    lim = [f for m, f in cs if m["kind"] == "limit"]
    broken = [(m["n"], m["kind"], x) for m, f in cs for x in [breach(m, f)] if x]
    print(f"stops under load: night {fast} of {len(stops)}, with the 26 before {n} of {d}; slowest {slow} ms")
    print(f"decision 1, stops ({WANT} of {STOPS_TODAY[1] + STOPS}, none over {SLOWEST} ms): {len(stops) == STOPS and n >= WANT and slow <= SLOWEST}")
    print(f"decision 2, every case: {not broken} {broken}")
    print(f"decision 3, the limit reached and clean 3 times: {sum(f['verdict'] == 'CLEAN' for f in lim) >= 3 and not any(f['verdict'] == 'NOT CLEAN' for f in lim)}")
    for m, f in cs:
        if show:
            print(json.dumps({"n": m["n"], "at": m["at"], "kind": m["kind"], "moment_ms": m.get("moment_ms"), **f}))
        elif f["verdict"] != "CLEAN" or f.get("slow_stop"):
            print(f"- {m['n']} {m['kind']}: {f['verdict']} {f['causes']} {f.get('not_due', '')} {f.get('slow_stop', '')}")


# ---------------------------------------------------------------- without a board

def simulate(begin, until, gap_missing=True, limit_fails=0):
    """The order over a night, with today's durations."""
    global utc
    real, now = utc, [begin]
    utc = lambda: now[0]
    try:
        r = Run.__new__(Run)
        r.st = {"cold": [], "full": [begin - 3600], "kept": [None, None], "card_va": None, "phase": "", "caps": 0}
        r.plan = {"limit": 3, "stops": json.loads(DRAW.read_text())["stops"] if DRAW.exists() else (["online"] * 40 + [60000] * 20), "prep": 1, "gap": 1}
        r.until, log, n, fails = until, [], {}, limit_fails
        hour = lambda t: int(t // 3600) * 3600
        while now[0] < until + 900:
            if r.over() and (not r.plan["stops"] or now[0] > until + 900):
                break
            if (r.plan["limit"] == 0 or len(r.st["cold"]) >= COLD_MAX) and r.st["card_va"] and (not r.st["kept"][1] or r.age(r.st["kept"][1]) >= COPY_AGE[1]) and r.st["card_va"] > (r.st["kept"][1] or 0):
                r.st["kept"][1] = r.st["card_va"]
            kind, x = r.choose()
            if kind == "wait":
                now[0] += 10
                n["wait"] = n.get("wait", 0) + 10
                continue
            t0 = now[0]
            if kind in ("limit", "prep"):
                r.st["cold"].append(t0)
                r.st["kept"] = [None, None]
            now[0] += {"limit": 1380, "prep": 850, "online": 200, "moment": 45 + (x or 0) / 1000, "gap": 650, "start": 640, "warm": 420, "mend": 640}[kind]
            if kind == "limit":
                r.st["full"].append(t0 + 400)
                r.st["card_va"] = hour(now[0])
                if fails:
                    fails -= 1
                else:
                    r.plan["limit"] -= 1
            elif kind == "prep":
                r.st["card_va"] = r.st["kept"][0] = hour(t0 - 900)
                r.plan["prep"], r.st["mend"] = 0, True
            elif kind == "mend":
                r.st["mend"] = False
            elif kind in ("online", "moment"):
                r.plan["stops"] = r.plan["stops"][1:]
            elif kind == "gap":
                r.plan["gap"], r.st["kept"][0], r.st["card_va"] = 0, None, hour(now[0] - 1200)
            elif kind in ("start", "warm"):
                r.st["card_va"] = hour(now[0] - 1200)
            n[kind] = n.get(kind, 0) + 1
            log.append((dt.datetime.fromtimestamp(t0).strftime("%H:%M"), kind))
        return n, log, r.plan, now[0]
    finally:
        utc = real


def selftest(p175):
    for w in ("torupdatefull", "torsavenow", "sdkeep 1", "sdback 0", "torfloorstay on", "torhold on", "tordue", "sdformat16", "torcancelat 0", "torwipe", "torstatus", "torarena", "mem"):
        assert k.ack_of(w)[0]
    b = dt.datetime(2026, 12, 26, 22, 55).timestamp()
    u = dt.datetime(2026, 12, 27, 7, 25).timestamp()
    for args in ({}, {"limit_fails": 1}, {"limit_fails": 3}):
        n, log, left, end = simulate(b, u, **args)
        print(args, n, "left", {a: (len(v) if isinstance(v, list) else v) for a, v in left.items()}, "limit at", [t for t, x in log if x == "limit"],
              "prep", [t for t, x in log if x == "prep"], "gap", [t for t, x in log if x == "gap"], "last stop", [t for t, x in log if x in ("online", "moment")][-1], "end", dt.datetime.fromtimestamp(end).strftime("%H:%M"))
        assert not left["stops"] and end < u + 1200 and log[0][1] == "limit" and n["limit"] <= COLD_MAX
        assert left["limit"] == 0
    # The reader against #175: r175e's case 9 has the limit and the start's cache; r175f's cold start 26 no limit; a cycle and a start as stops.
    for d, num, kind, want in (("e", 9, "limit", "start's cache"), ("f", 26, "limit", "no refresh was asked for"), ("f", 29, "online", None), ("f", 28, "online", None), ("f", 4, "gap", None)):
        root = Path(p175) / d
        m = next(json.loads(x) for x in (root / "cases.jsonl").read_text().splitlines() if json.loads(x)["n"] == num)
        t = (root / "runs" / m["run"] / "device.uart").read_bytes()[m["log"][0]:m["log"][1]].decode("latin1")
        f, _ = judge({"kind": kind, "load": True, "kept_va": 1798286400}, t, {"refused": 0, "escaped": 0})
        print(d, num, kind, f["verdict"], f["causes"], f.get("also"), {x: f.get(x) for x in ("held", "decoder_live_b", "stop_ms", "online_s", "due_row", "missing", "slow_stop", "guards")})
        if want:
            assert any(want in x for x in f["causes"] + (f.get("also") or [])), f["causes"]
    print("PASS selftest")


if __name__ == "__main__":
    if sys.argv[1] == "--draw":
        import secrets
        out = Path(sys.argv[2])
        assert not out.exists(), "drawn once, before the run"
        x = ["online"] * 40 + [secrets.randbelow(START_MS) for _ in range(20)]
        secrets.SystemRandom().shuffle(x)
        out.write_text(json.dumps({"start_ms": START_MS, "stops": x}) + "\n", encoding="utf-8", newline="\n")
        print(out.read_text())
        sys.exit()
    if sys.argv[1] == "--selftest":
        selftest(sys.argv[2])
        sys.exit()
    root = Path(sys.argv[1]).resolve()
    if "--sum" in sys.argv:
        total(root, "--cases" in sys.argv)
        sys.exit()
    sys.path.insert(0, str(root / "py"))   # pyserial and esptool; a detached start has no environment of ours
    os.environ.update(PYTHONPATH=str(root / "py"), PYTHONUTF8="1")
    k.LABEL = json.loads((root / "image.json").read_text())["label"]
    opt = dict(zip(sys.argv[2::2], sys.argv[3::2]))
    when = lambda x: dt.datetime.fromisoformat(opt[x]).timestamp()
    run = Run(root, when("--until"), when("--hard") if "--hard" in opt else when("--until") + 1500)
    try:
        run.main()
    except BaseException:
        import traceback
        run.log(traceback.format_exc())
        run.st["end"] = "the runner failed: see soak.log"
        run.save("failed")
        raise
