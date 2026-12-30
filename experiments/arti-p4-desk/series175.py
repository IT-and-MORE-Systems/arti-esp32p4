"""#175 (LAB ONLY): the series on one image: the first connection beside a refresh, with the refresh's hold and without it.
Host script only; the plan is in docs/engineering/175-plan.md. Port, commands with their acknowledgement, faults and the kinds cold, cycle
and stop are soak174.py's, their judgement is sum174.py's. New here: starts from a kept older directory (`sdkeep`, `sdback`) whose refresh is
due at once (`tordue`), followed until the relay is online and the newer directory is saved.

  python -B series175.py PRIVATE --install         identity check, the image with --hold (no start)
  python -B series175.py PRIVATE --until TIME      the plan, from where it stands; then Tor stopped and wiped
  python -B series175.py PRIVATE --sum             every case from the raw logs
  python -B series175.py --selftest [PRIVATE_174]  the parts without a board; the reader against #174's five starts

PRIVATE: as soak174.py's, and image.json {"label", "app"}. Written there: plan.json (what is left), and soak174.py's files."""
import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import soak174 as k  # noqa: E402
import sum174 as s  # noqa: E402
from soak174 import E, READY, Bad, End, Lost, Reset, utc  # noqa: E402

k.ACK = [("torhold", E("lab_175"), 30), ("tordue", E("lab_175"), 30), ("torfloorstay", E("lab_175"), 30),
         ("sdkeep", E("sdkeep"), 120), ("sdback", E("sdback"), 120), ("tortimes", E("lab_175"), 30), ("tordropanswer", E("lab_175"), 30), ("torwait", E("lab_175"), 30)] + [
    (f"xopen {i}", rb'"event":"xopen(?:_refused)?","slot":%d' % i, 140) for i in range(3, 8)] + k.ACK
TLS = re.compile(r"SMP_TLS: TLS handshake failed: wolfSSL error (-?\d+)")
LIMIT_MS = 120_000
SAVE_S, ONLINE_S = 1200, 600
# A kept directory is used from 80 minutes after its valid-after (most caches have a newer one; 100 before 18:40 on 2026-12-26) to 162 (never urgent: 170 less a loaded start
# and its hold). Two are kept, so that the next one is there when the first is too old.
USE = (80, 162)

# The order, fixed before the run (175-plan.md, the last addendum): H with the hold, O without it; upper case under the load.
ORDER = "HHOHHHHHHHH" + "hhohhh"


def items():
    return [["start", c.isupper(), c.upper() == "H"] for c in ORDER]


def first_plan():
    n = {c: ORDER.count(c) for c in "HOho"}
    assert n == {"H": 10, "O": 1, "h": 5, "o": 1}
    return {"start": items(), "full": [True, True, True, False], "lost": 1, "cold": ["cut", "whole", "whole"], "cycle": [False] * 5 + [True] * 5,
            "held": 1, "exits": 1, "learn": 1}


# ---------------------------------------------------------------- the reader

def judge(meta, text, before=None, after_text="", _base=s.judge):
    """The new kinds; the others are sum174.py's."""
    if meta["kind"] not in ("start", "full", "held", "coldcut", "exits", "lost", "learn"):
        return _base(meta, text, before, after_text)
    c = s.Case(text)
    out, counters = s.common(c, before)
    load, bad, invalid = meta.get("load", False), [], list(meta.get("invalid", []))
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
    begin = (c.pos("tor_start") or [0])[0]
    if meta.get("kept_va"):
        # r175f's cases 4 and 5: the copy was not the directory its label said, but one past its end.
        m = re.search(r'"event":"dir_loaded".{0,600}?"newest_va":(\d+)', text, re.S)
        out["loaded_va"] = int(m[1]) if m else None
        if m and int(m[1]) != meta["kept_va"]:
            invalid.append(f"loaded the directory of {dt.datetime.fromtimestamp(int(m[1])):%H:%M}, not the kept one of {dt.datetime.fromtimestamp(meta['kept_va']):%H:%M}")
    out["peak"] = max([r.get("peak", 0) for p, r in c.by.get("region", []) if p >= begin] or [0]) or None
    if out["peak"] and out["peak"] >= 8_000_000:
        bad.append(f"region peak {out['peak']}")
    acts = [r for r in c.get("act") if r.get("req_max")]
    out["save_req_max"] = {a: max(r["req_max"] for r in acts if r["act"] == a) for a in ("save", "compact") if any(r["act"] == a for r in acts)}
    out["refusals"] = [r["last"] for r in c.get("act_misc") if r.get("refusals")][-1:]
    rd = s.ready_facts(c, begin)
    ready = rd["ready_at"]
    if meta["kind"] == "coldcut":
        if ready is None:
            bad.append("no READY")
        out["ready_s"] = rd["ready_s"]
        out["cut_in"] = "slot" if not c.get("save_slot_done") else "compact"
        if any(s.saved_ok(r) for r in c.get("dir_saved")):
            invalid.append("the save was complete before the stop")
    elif meta["kind"] in ("lost", "learn"):
        out["ready_s"] = rd["ready_s"]
        if ready is None:
            bad.append("no READY")
        tm = c.get("circ_times", begin)
        out["times"] = [[round((r["ms"] - ready) / 1000) if ready else None, r["seen"], r["learning"], r["base_ms"]] for r in tm]
        if any(not r["learning"] for r in tm[:1]):
            invalid.append("the times were not taken as new")
        if meta["kind"] == "lost":
            step = {r["at"]: r.get("steps") for r in c.get("stream_open", begin)}
            near = lambda x: next((v for at, v in step.items() if abs(at - x["at"] - x["ms"]) < 400), None)
            x = [[r["slot"], s.RC.get(r["rc"], r["rc"]), r["ms"], near(r)] for r in c.get("xopen", begin)]
            out["lost_opens"] = x
            lost = lambda v: bool(v) and (v.get("answer") or [0])[0] >= 2 or bool(v) and v.get("at") == "answer"
            three, stock = [v for v in x if v[0] in (4, 5, 6)], [v for v in x if v[0] == 7]
            if len(three) != 3 or not all(lost(v[3]) for v in three) or not stock or not lost(stock[0][3]):
                invalid.append("an answer was not dropped")
            if any(v[1] != "ok" or v[2] >= 120_000 for v in three):
                bad.append("an open with the change did not work inside 120 s")
    elif meta["kind"] != "exits":
        dl = c.first("dir_loaded", begin)
        out["loaded_slot"] = (dl.get("loaded") or {}).get("slot", "?") if dl else "?"
        g = c.first("guards_same", begin)
        out["guards"] = [g.get(x) for x in ("loaded", "in_use", "primary")] if g else None
        if g and 0 in out["guards"]:
            bad.append(f"Guards not the same {out['guards']}")
        out.update(ready_s=rd["ready_s"], online_s=None)
        if ready is None or (rd["ready_s"] or 0) > 600:
            bad.append("no READY within 600 s")
        else:
            ph = [(r["phase"], r["ms"]) for _, r in c.phases() if r["ms"] >= ready]
            on = next((ms for n, ms in ph if n in ("ready", "dir_update")), None)
            out["online_s"] = round((on - ready) / 1000, 1) if on else None
            stop = (c.pos("tor_stopping") or [len(text)])[0]
            # From READY on: the session before may print its broken one after this start's first rows.
            out["tls_failed"] = len(TLS.findall(text[min((c.pos("tor_ready") or [begin])[0], stop):stop]))
            fc = c.first("first_connection", begin)
            out["stands_s"] = round(fc["after_ready_ms"] / 1000, 1) if fc else None
            hold = [r for r in c.get("refresh_hold", begin) if r.get("end")]
            out["hold"] = [[r["end"], r.get("waited_ms"), r.get("after_ready_ms")] for r in hold]
            if any((r.get("after_ready_ms") or 0) > LIMIT_MS for r in hold):
                bad.append("a refresh held longer than its limit")
            req = [r for p, r in c.by.get("cons_answer", []) if p > begin and r["ms"] >= ready]
            body = [r["ms"] for r in c.get("dir_body", begin) if r.get("kind") == 0 and r["ms"] >= ready]
            out["answers"] = [[r.get("cache"), r["status"], r.get("newer_s")] for r in req]
            out["refresh_body_s"] = round((body[0] - ready) / 1000, 1) if body else None
            if out["tls_failed"] and meta.get("hold"):
                bad.append(f"{out['tls_failed']} broken handshakes with the hold")
        opens = [r for r in c.get("stream_open", begin) if r.get("onion")]
        out["opens"] = [[s.RC.get(r["rc"], r["rc"]), r["ms"], r.get("steps")] for r in opens if ready and r["at"] - r["ms"] >= ready - 1000][:12]
        if meta["kind"] == "full":
            # A request for the whole document names no directory it has: only the encodings it takes.
            out["full_requests"] = len(re.findall(r'dirreq path=/tor/status-vote/current [^\n]*headers=\["accept-encoding"\]', text[begin:]))
            out["bodies"] = [[r.get("enc"), r.get("path")] for r in c.get("dir_body", begin) if r.get("kind") == 0]
            if not out["full_requests"]:
                invalid.append("no request for the whole document")
        if meta["kind"] in ("start", "full"):
            kept = meta.get("kept_va") or 0
            good = [r for r in c.get("dir_saved", begin) if s.saved_ok(r) and r["saved"]["newest_va"] > kept]
            newer = [r for r in out.get("answers", []) if r[2] and r[2] > 0]
            out["used"] = bool(newer)
            if good:
                r = good[0]
                end = (r.get("res") or {}).get("t_ms")
                out["save_ms"] = [r["saved"].get("ms"), r["compact"]["saved"].get("ms")]
                # A case may hold two refreshes (the start's own and the one asked for): a save is measured
                # from the last body that came before the save began, and the slowest counts.
                # (Before: always from the first body; a garbled row of the first save made that 1365 s.)
                pairs = []
                for g in good:
                    e_ms = (g.get("res") or {}).get("t_ms")
                    b0 = [b for b in body if e_ms and b <= e_ms - (g["saved"].get("ms") or 0)] if ready else []
                    pairs.append(round((e_ms - b0[-1]) / 1000) if b0 else None)
                out["saves_after_s"] = pairs
                out["saved_after_refresh_s"] = max([x for x in pairs if x is not None], default=None)
                slots = len(c.get("save_slot_done", begin))
                if slots > len(good):
                    out["save_rows_unreadable"] = slots - len(good)
                out["deferred"] = [r.get("deferred_low_memory"), r.get("deferred_145")]
                if (out["saved_after_refresh_s"] or 0) > SAVE_S:
                    bad.append(f"saved {out['saved_after_refresh_s']} s after the refresh")
            elif not newer and ready:
                out["not_due"] = "no cache had a newer directory"
            else:
                bad.append("the newer directory was not saved")
            if out["online_s"] is None:
                bad.append("the relay was not online")
        if meta["kind"] == "held":
            n = [r for r in c.get("refresh_hold", begin)]
            out["held_at_stop"] = bool(n) and n[-1].get("end") == "stopped"
            if not out["held_at_stop"]:
                invalid.append("no refresh was held when the stop came")
    if meta["kind"] == "exits":
        x = [r for r in c.get("xopen") if r.get("slot", -1) < 3]
        out["exits"] = [[r["rc"], r["ms"]] for r in x]
        if len(x) != 3 or any(r["rc"] for r in x):
            bad.append(f"exits {out['exits']}")
    else:
        f = s.stop_facts(c)
        out.update(f or {})
        bad += s.stop_causes(f, load)
    out["verdict"] = "INVALID" if invalid else "NOT CLEAN" if bad else "NOT DUE" if out.get("not_due") else "CLEAN"
    out["causes"] = invalid or bad
    return out, counters


s.judge = judge


# ---------------------------------------------------------------- the runner

class Run(k.Run):
    def __init__(self, root, until):
        super().__init__(root, until, None)
        f = root / "plan.json"
        self.plan = json.loads(f.read_text()) if f.exists() else first_plan()
        self.st.setdefault("kept", [None, None])
        if self.st.get("end") is None and self.st.get("run"):
            self.st["card_va"] = None   # cut in the middle: what is on the card is known again after the next load
        self.keep_plan()

    def keep_plan(self):
        (self.root / "plan.json").write_text(json.dumps(self.plan))

    def rx(self, at, ev):
        return self.rows(at, ev)

    def online(self, at):
        """READY, then the relay online (any phase that shows only with it), both of the new start."""
        at = self.from_start(at)
        if at is None or not self.wait(READY, 600, at):
            return False
        end = time.monotonic() + ONLINE_S
        while time.monotonic() < end:
            c = s.Case(self.port.part(at).decode("latin1"))
            r = s.ready_facts(c, 0)["ready_at"]
            if r and any(x["phase"] in ("ready", "dir_update") and x["ms"] >= r for _, x in c.phases()):
                return True
            self.nap(3)
        return True

    def saved(self, at, kept):
        """Until the newer directory is saved; ends early if no cache has one."""
        end, began = time.monotonic() + SAVE_S + 300, None
        while time.monotonic() < end:
            if any(s.saved_ok(r) and r["saved"]["newest_va"] > kept for r in self.rx(at, "dir_saved")):
                self.nap(1)
                return True
            a = [r for r in self.rx(at, "cons_answer")]
            if a and began is None:
                began = time.monotonic()
                end = min(end, began + SAVE_S + 60)
            if began and time.monotonic() - began > 240 and all(r["status"] != 200 for r in a):
                return False
            self.nap(4)
        return False

    def go(self):
        """A boot without its marker waits for `torgo`."""
        if self.wait(E("hold"), 3, self.boot_at):
            self.send("torgo")

    def whole_row(self, at, ev):
        """The answer's row, once its line is complete (the acknowledgement is its first half: r175f after case 25)."""
        end = time.monotonic() + 5
        while time.monotonic() < end and not self.rx(at, ev):
            time.sleep(0.1)
        return self.rx(at, ev)

    # ---- the kept directories: st["kept"] = [valid-after or None] * 2
    def place(self):
        """The usable kept directory (the older one of two), or None."""
        v = [(va, i) for i, va in enumerate(self.st["kept"]) if va and USE[0] <= (utc() - va) / 60 < USE[1]]
        return min(v)[1] if v else None

    def usable(self):
        return self.place() is not None

    def keep(self):
        """The card's directory is copied if it is younger than both copies, over one that is too old or empty (Tor is stopped)."""
        have = self.st.get("card_va")
        kept = self.st["kept"]
        if not have or any(va and va >= have for va in kept):
            return
        free = [i for i, va in enumerate(kept) if not va or (utc() - va) / 60 >= USE[1]]
        if not free:
            return
        r = self.whole_row(self.send(f"sdkeep {free[0]}"), "sdkeep")
        if not r or not r[-1].get("ok"):
            raise Bad("sdkeep failed")
        kept[free[0]] = have
        self.log(f"kept in {free[0]}: the directory of {dt.datetime.fromtimestamp(have):%H:%M}")
        self.save()

    def note_card(self, at):
        v = [r["saved"]["newest_va"] for r in self.rx(at, "dir_saved") if s.saved_ok(r)]
        if v:
            self.st["card_va"] = v[-1]

    def back(self):
        i = self.meta["place"]
        self.st["card_va"] = None
        r = self.whole_row(self.send(f"sdback {i}"), "sdback")
        if not r or not r[-1].get("ok") or r[-1].get("files", 0) < 2:
            raise Bad("sdback failed")
        self.st["card_va"] = self.st["kept"][i]

    def from_kept(self):
        i = self.place()
        return {"place": i, "kept_va": self.st["kept"][i]}

    def case(self, kind, body, **meta):
        """As soak174.py's; and what is on the card afterwards (a refresh of Tor's own may have been saved in any case)."""
        a = self.port.size()
        f = super().case(kind, body, **meta)
        try:
            self.note_card(a)
            c = s.Case(self.port.part(a).decode("latin1"))
            dl = c.first("dir_loaded")
            if self.st.get("card_va") is None and dl and (dl.get("loaded") or {}).get("newest_va") and not c.get("sdformat"):
                self.st["card_va"] = dl["loaded"]["newest_va"]
        except Exception as e:  # noqa: BLE001 - #180: the case is written already; only what is on the card stays unknown
            self.log(f"after the case: {type(e).__name__}")
        self.save()
        return f

    # ---- the new kinds
    def start(self, load, hold):
        def body():
            self.back()
            self.send("torfloorstay on")
            self.send("torhold on" if hold else "torhold off")
            self.send("tordue")
            at = self.send("torstart")
            self.running = True
            if self.online(at):
                self.saved(at, self.meta["kept_va"])
            self.note_card(at)
            self.status()
            self.figures()
            self.stop_and_wipe()
        return self.case("start", body, hold=hold, **self.from_kept())

    def full(self):
        def body():
            self.back()
            self.send("torfloorstay on")
            self.send("torhold on")
            at = self.send("torstart")
            self.running = True
            self.online(at)
            for i in range(3):
                self.send(f"xopen {i} 5223 60000 {{o}}")
            self.nap(3)
            r = self.rx(self.send("xlist"), "xlist")
            self.meta["streams"] = [r[-1].get("open"), r[-1].get("live")] if r else None
            # The switch holds for one request: one that got no answer is asked for again, or the next one would be an ordinary one.
            at2, self.meta["asked_full"] = self.port.size(), 0
            for _ in range(6):
                a = self.send("torupdatefull")
                self.meta["asked_full"] += 1
                self.wait(rb'"kind":0,|"kind":0}|"status":0,|"status":0}|"status":304', 120, a)
                self.nap(2)
                if any(r.get("kind") == 0 for r in self.rx(a, "dir_body")):
                    break
            self.st["full"].append(utc())
            self.saved(at2, self.meta["kept_va"])
            self.note_card(at)
            r = self.rx(self.send("xlist"), "xlist")
            self.meta["streams_after"] = [r[-1].get("open"), r[-1].get("live")] if r else None
            self.status()
            self.figures()
            self.send("xclose 8")
            self.stop_and_wipe()
        return self.case("full", body, **self.from_kept())

    def held(self):
        def body():
            self.back()
            self.send("torhold on")
            self.send("tordue")
            at = self.send("torstart")
            self.running = True
            if not self.wait(E("refresh_hold"), 600, at):
                raise Bad("no refresh was held")
            self.nap(1)
            self.stop_and_wipe()
        return self.case("held", body, **self.from_kept())

    def coldcut(self):
        """A cold start stopped in its first save."""
        def body():
            r = self.rx(self.send("sdformat16"), "sdformat")
            if r and (r[-1].get("card_rc") or r[-1].get("fatfs_rc")):
                raise Bad("the card was not formatted")
            self.st["card_va"], self.st["kept"] = None, [None, None]
            self.nap(3)
            self.st["cold"].append(utc())
            at = self.send("torstart")
            self.running = True
            if not self.wait(READY, 600, at):
                return
            end = time.monotonic() + 900
            while time.monotonic() < end:   # the save's phase: its holder is 1 in the resources, else its first gap row
                self.send("torsavestate")
                r = self.rx(at, "save_state")
                if r and r[-1].get("saving"):
                    break
                self.nap(3)
            self.nap(20)
            self.stop_and_wipe()
        return self.case("coldcut", body)

    def exits(self):
        def body():
            for i in range(3):
                self.send(f"xopen {i} 5223 60000 {{n}}")
            self.nap(2)
            self.send("xclose 8")
        return self.case("exits", body)

    def cold_whole(self):
        self.st["kept"] = [None, None]   # the card is formatted
        f = self.cold()
        if f.get("save", [False])[0]:
            m = self.meta
            v = [r["saved"]["newest_va"] for r in s.Case(self.port.part(*m["log"]).decode("latin1")).get("dir_saved") if s.saved_ok(r)]
            self.st["card_va"] = v[-1] if v else None
        return f

    def lost(self):
        """Times as on a new device; one answer dropped in each of three opens with the change, then in one as stock and in the open 5 s after it."""
        def body():
            self.send("tortimes new")
            self.send("torwait built")
            try:
                at = self.send("torstart")
                self.running = True
                self.online(at)
                self.nap(5)
                for i in (4, 5, 6):
                    self.send("tordropanswer")
                    self.send(f"xopen {i} 5223 120000 {{o}}")
                    self.nap(2)
                self.send("torwait stock")
                self.send("tordropanswer")
                self.send("xopen 7 5223 120000 {o}")
                self.nap(5)
                self.send("xopen 7 5223 120000 {o}")
                self.nap(2)
                self.send("xclose 8")
            finally:
                if not self.port.lost:
                    self.send("torwait built")
            self.figures()
            self.stop_and_wipe()
            self.send("tortimes stored")   # after the stop: its last write would store the test's times (r175f's case 6 did)
        return self.case("lost", body)

    def learn(self):
        """How long a new device needs for its times: a session that is only connected, until it has them (at most 40 minutes)."""
        def body():
            self.send("tortimes new")
            try:
                at = self.send("torstart")
                self.running = True
                self.online(at)
                self.wait(rb'"event":"circ_times"[^\n]*"learning":false', 2400, at)
            finally:
                self.figures()
            self.stop_and_wipe()
            self.send("tortimes stored")   # after the stop, see `lost`
        return self.case("learn", body)

    # ---- the order
    def switch(self, load):
        if self.load != load:
            try:
                self.set_load(load)
            except (Bad, Reset) as e:
                self.recover(e)

    def stopped(self):
        if self.running:
            self.case("stop", self.stop_and_wipe)

    def take(self, kind, facts):
        """A counted case leaves the plan; an invalid one or one without a newer directory is made again (and stays in the table)."""
        if facts["verdict"] == "NOT DUE":
            self.st["not_due"] = self.st.get("not_due", 0) + 1
        elif kind in ("start", "full") or kind == "cold" and self.meta["kind"] == "cold":
            self.st["not_due"] = 0
        if facts["verdict"] in ("CLEAN", "NOT CLEAN"):
            self.plan[kind] = self.plan[kind][1:] if isinstance(self.plan[kind], list) else 0
            self.keep_plan()
            return True
        return False

    def step(self):
        """The next case. Returns False when nothing is left."""
        p = self.plan
        full_ok = not self.st["full"] or utc() - self.st["full"][-1] >= 3600
        if not self.running:
            self.keep()   # a loaded refresh brought a younger one
        loaded = [i for i, x in enumerate(p["start"]) if x[1]]
        core = bool(loaded) or any(p["full"])   # by importance: these, then the cold starts, then the rest
        # Twice in a row the caches had nothing newer: a cold start does not need that, and an hour's copy grows old meanwhile.
        if self.st.get("not_due", 0) >= 2 and p["cold"] and self.cold_allowed():
            self.stopped()
            self.switch(True)
            self.send("torfloorstay on" if core or p["held"] or p["start"] else "torfloorstay off")
            self.take("cold", self.coldcut() if p["cold"][0] == "cut" else self.cold_whole())
        elif self.usable() and p["full"] and full_ok and (p["full"][0] or not (loaded or p["cold"])):
            self.stopped()
            self.switch(p["full"][0])
            self.take("full", self.full())
        elif self.usable() and p["start"] and (p["start"][0][1] or not p["cold"]):
            self.stopped()
            _, load, hold = p["start"][0]
            self.switch(load)
            self.take("start", self.start(load, hold))
        elif p["lost"]:
            self.stopped()
            self.switch(False)
            self.take("lost", self.lost())
        elif self.usable() and p["held"] and not p["cold"]:
            self.stopped()
            self.take("held", self.held())
        elif p["cold"] and self.cold_allowed() and (not core or self.colds_now()):
            self.stopped()
            self.switch(True)
            # The floor rises with a save again once no copy is needed any more.
            self.send("torfloorstay on" if p["start"] or p["full"] or p["held"] else "torfloorstay off")
            self.take("cold", self.coldcut() if p["cold"][0] == "cut" else self.cold_whole())
        elif p["cycle"] and self.st.get("card_va") and not (p["cold"] and not self.usable_soon() and self.cold_allowed()):
            self.switch(p["cycle"][0])
            if not self.running:
                self.send("torfloorstay on")
                self.warm()
            if self.running:
                self.take("cycle", self.cycle(False))
        elif p["exits"] and self.st.get("card_va"):
            if not self.running:
                self.switch(False)
                self.warm()
            self.take("exits", self.exits())
        elif p["learn"] and not any(v for k_, v in p.items() if k_ != "learn"):
            self.stopped()
            self.switch(False)
            self.take("learn", self.learn())
        elif any(p.values()):
            self.stopped()
            self.keep()
            self.save("waiting for a directory of the right age, or for the next cold start allowed")
            self.idle(20)
        else:
            return False
        return True

    def usable_soon(self):
        """A copy waits for its hour (then cycles fill the time)."""
        return any(va and (utc() - va) / 60 < USE[1] for va in self.st["kept"]) and bool(self.plan["start"] or self.plan["full"] or self.plan["held"])

    def colds_now(self):
        """A cold start formats the card, the copies too: only while none is usable, and at a minute at which it fetches a directory that
        is usable soon (the caches have a new one from about minute 20 on), or when no other case needs a copy."""
        if not (self.plan["start"] or self.plan["full"] or self.plan["held"]):
            return True
        return not self.usable() and not 18 <= utc() % 3600 / 60 < 50 and all(not va or (utc() - va) / 60 < USE[0] - 45 or (utc() - va) / 60 >= USE[1] for va in self.st["kept"])

    def main(self):
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
        img = json.loads((self.root / "image.json").read_text())
        app = self.root / "matched" / img["label"] / "sg_desk_device.bin"
        if hashlib.sha256(app.read_bytes()).hexdigest() != img["app"]:
            raise SystemExit("not the image of image.json")
        if not self.st["bridge"]:
            raise SystemExit("no identity check yet: --install first")
        self.st["run"] = f"S175{chr(ord('a') + self.st.setdefault('runs', 0))}"
        self.st["runs"] += 1
        self.port = k.Port(self.root / "runs" / self.st["run"], self.st["bridge"])
        self.log(f"--- run {self.st['run']} pid {os.getpid()} until {self.until and dt.datetime.fromtimestamp(self.until)}")
        why = "finished"
        try:
            if self.st.get("held_board"):
                self.st["held_board"] = False

                def first():
                    self.boot(pulse=True)
                    self.running = True
                    self.meta["fresh_boot"], self.before, self.fresh = True, {"refused": 0, "escaped": 0}, False
                    self.go()
                    if not self.wait(READY, 60, self.boot_at):
                        self.log("no READY within 60 s of the first boot (no loop)")
                    self.ready_and_open(self.boot_at)
                    self.status()
                    self.figures()
                self.case("warm", first)
            else:
                try:
                    self.boot_seen = self.port.size()
                    self.load = True
                    self.set_load(False)
                    self.stop_and_wipe()
                except (Bad, Reset) as e:
                    self.recover(e)
            while not self.over() and self.step():
                pass
            self.stopped()
            self.set_load(False)
            self.figures()
        except End as e:
            why = str(e)
        except (Bad, Reset) as e:
            why = f"at the end: {e}"
        self.log(f"END: {why}; left {json.dumps({a: b for a, b in self.plan.items() if b})}")
        self.st["end"] = why
        self.save("ended")
        self.port.stop = True
        time.sleep(0.3)
        self.port.close()


# ---------------------------------------------------------------- the sum

def med(v):
    v = [x for x in v if x is not None]
    return f"{statistics.median(v):.1f} / {max(v):.1f}" if v else "-"


def total(root):
    cs = s.load_cases(root)
    print("| Load | Hold | Counted | Clean | Relay online: median / slowest (s) | Starts with a broken handshake (in all) | Refresh began after READY: median / slowest (s) | Saved after it: median / slowest (s) |\n| --- | --- | --- | --- | --- | --- | --- | --- |")
    for load in (True, False):
        for hold in (True, False):
            f = [f for m, f in cs if m["kind"] == "start" and bool(m.get("load")) == load and m.get("hold") == hold and f["verdict"] in ("CLEAN", "NOT CLEAN")]
            if f:
                print(f"| {'yes' if load else 'no'} | {'yes' if hold else 'no'} | {len(f)} | {sum(x['verdict'] == 'CLEAN' for x in f)} | {med([x['online_s'] for x in f])} | "
                      f"{sum(bool(x.get('tls_failed')) for x in f)} ({sum(x.get('tls_failed') or 0 for x in f)}) | {med([x.get('refresh_body_s') for x in f])} | {med([x.get('saved_after_refresh_s') for x in f])} |")
    print("\nOther kinds:")
    for kind in ("full", "lost", "cold", "coldcut", "cycle", "held", "exits", "learn", "warm", "stop"):
        for load in (False, True):
            v = [f["verdict"] for m, f in cs if m["kind"] == kind and bool(m.get("load")) == load]
            if v:
                print(f"- {kind}, load {int(load)}: " + ", ".join(f"{x} {v.count(x)}" for x in sorted(set(v))))
    for load in (False, True):
        v = [f["stop_ms"] for m, f in cs if bool(m.get("load")) == load and f.get("stop_ms") is not None]
        if v:
            print(f"stops, load {int(load)}: {len(v)}, within 2 s {sum(x <= 2000 for x in v)}, slowest {max(v)} ms")
    a = [f for _, f in cs]
    print("peak", max(f["peak"] or 0 for f in a), "refused", sum(f["refused"] for f in a), "escaped", sum(f["escaped"] for f in a),
          "leaks", [max(f["leaks"][i] or 0 for f in a) for i in range(3)], "integrity", sum(len(f["integrity"]) for f in a))
    print("internal RAM at a start:", [x for f in a for x in f["internal_at_start"]])
    print("largest block of a save:", {x: max((f.get("save_req_max") or {}).get(x, 0) for f in a) for x in ("save", "compact")})
    for m, f in cs:
        if "--cases" in sys.argv:
            print(json.dumps({"n": m["n"], "at": m["at"], "kind": m["kind"], "load": m.get("load"), "hold": m.get("hold"), "streams": [m.get("streams"), m.get("streams_after")], **f}))
        elif f["verdict"] != "CLEAN":
            print(f"- {m['n']} {m['kind']} load {int(bool(m.get('load')))} hold {m.get('hold')}: {f['verdict']} {f['causes']} {f.get('not_due', '')}")


def selftest(root174=None):
    p = first_plan()
    assert len(p["start"]) == 17
    for w in ("torhold on", "tordue", "torfloorstay on", "sdkeep 0", "sdback 1", "torupdatefull", "xopen 1 5223 60000 {n}", "torsavestate"):
        k.ack_of(w)
    r = Run.__new__(Run)
    r.st, r.plan = {"kept": [utc() - 120 * 60, utc() - 60 * 60], "card_va": None, "full": [], "cold": []}, p
    assert r.place() == 0 and not r.colds_now()
    r.st["kept"] = [utc() - 165 * 60, utc() - 105 * 60]
    assert r.place() == 1
    r.st["kept"] = [None, utc() - 60 * 60]
    assert not r.usable() and not r.colds_now()   # it is usable soon: the card is not formatted
    if root174:   # #174's five starts beside a refresh, by this reader: online and broken handshakes as in its report
        want = {25: (48, 0), 53: (314, 2), 98: (177, 1), 120: (242, 1), 171: (201, 2)}
        metas = [json.loads(x) for x in (Path(root174) / "cases.jsonl").read_text().splitlines()]
        t = (Path(root174) / "runs" / "S174b" / "device.uart").read_bytes().decode("latin1")
        for m in metas:
            if m["n"] in want:
                a, b = m["log"]
                piece = t[a:b + 700_000]
                at = [x.start() for x in re.finditer(r'"event":"tor_start"', piece)]
                stop = [x.start() for x in re.finditer(r'"event":"tor_stopped"', piece)]
                i = next(q for q in at if q > stop[0]) if m["kind"] == "cycle" else at[0]
                piece = piece[piece.rfind("\n", 0, i) + 1:]
                e = piece.find('"event":"tor_stopping"')
                f, _ = judge({"kind": "start", "load": True, "hold": False}, piece[:e + 30], {"refused": 0, "escaped": 0})
                assert (round(f["online_s"]), f["tls_failed"]) == want[m["n"]], (m["n"], f["online_s"], f["tls_failed"])
        print("PASS reader against #174's five starts")
    print("PASS selftest")


k.ACK.append(("torsavestate", E("save_state"), 60))

if __name__ == "__main__":
    if sys.argv[1] == "--selftest":
        selftest(*sys.argv[2:3])
        sys.exit()
    root = Path(sys.argv[1]).resolve()
    if "--sum" in sys.argv:
        total(root)
        sys.exit()
    sys.path.insert(0, str(root / "py"))
    os.environ.update(PYTHONPATH=str(root / "py"), PYTHONUTF8="1")
    k.LABEL = json.loads((root / "image.json").read_text())["label"]
    opt = dict(zip(sys.argv[2::2], sys.argv[3::2]))
    run = Run(root, dt.datetime.fromisoformat(opt["--until"]).timestamp() if "--until" in opt else None)
    if "--install" in sys.argv:
        b = k.bridge()
        ok = b and run.esptool("install")
        if ok:
            run.st.update(bridge=b, held_board=True, end=None)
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
