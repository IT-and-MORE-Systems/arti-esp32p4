"""#174 (LAB ONLY): judges the cases of the long run (docs/engineering/174-definition.md) and sums them up.

  python -B sum174.py PRIVATE [--cases] [--md]     the run in PRIVATE (cases.jsonl, runs/*/device.uart)
  python -B sum174.py --old PRIVATE_092 RUN ...    test: cuts #172's logs at their starts and stops and judges every start and stop

The runner writes where each case begins and ends in the log; everything else is read here from the board's rows, by the same
functions while the run goes on and afterwards. Counts, times and phase names only: no host, no address, no relay label."""
import json
import re
import statistics
import sys
from pathlib import Path

DEC = json.JSONDecoder()
HEAD = re.compile(r'SG\d+ (?=\{)|^(?=\{")', re.M)   # the second: a row whose "SGnn " went out before another task's line
# A whole line of another task that was printed into the middle of a row.
INSERT = re.compile(r'SG\d+ (?:\{|STACK|FLASH|LINK)[^\n]*\n| (?:INFO|WARN|ERROR|DEBUG) [a-z][^\n]*\n|[IWE] \(\d+\) [^\n]*\n')
START_PHASES = {"net_link", "net_dhcp", "guards_load", "clock", "guards_connect", "dir_stored", "dir_consensus", "dir_certs",
                "dir_microdescs", "first_circuit"}
PANIC = re.compile(r"Guru Meditation|abort\(\) was called|stack overflow|Stack protection fault|CORRUPT HEAP|assert failed")
RESTART = "Unable to download a usable directory. (We will restart"
HARMLESS = ("no valid header", "no compact file")
RC = {0: "ok", -1: "TIMEOUT", -2: "CLOSED", -3: "ERR_IO", -4: "ERR_RESOLVE", -5: "ERR_REFUSED", -6: "ERR_UNREACHABLE", -7: "NOT_READY", -8: "CANCELLED",
      -9: "ERR_NOMEM", -10: "ERR_ARG", -11: "ERR_INTERNAL"}


def decode(text, at):
    """The row whose `{` is at `at`; lines of other tasks printed into it are taken out."""
    try:
        return DEC.raw_decode(text, at)[0]
    except ValueError:
        pass
    seg = text[at:at + 40000]
    for _ in range(8):
        m = INSERT.search(seg, 1)
        if not m:
            return None
        seg = seg[:m.start()] + seg[m.end():]
        try:
            return DEC.raw_decode(seg, 0)[0]
        except ValueError:
            continue
    return None


# #180: the shape of what the readers take from a row. Two tasks that print into each other can leave text that still parses, with
# one row's value under the other's name (night 2026-12-29, case 86: a list became a string). Such a row is skipped and counted.
NUM = (int, float)


def _is(*types):
    return lambda v: isinstance(v, types) and not (isinstance(v, bool) and bool not in types)


def _or_none(ok):
    return lambda v: v is None or ok(v)


def _list(ok):
    return lambda v: isinstance(v, list) and all(ok(x) for x in v)


def _dict(required=(), **fields):
    return lambda v: isinstance(v, dict) and all(k in v for k in required) and all(ok(v[k]) for k, ok in fields.items() if k in v)


num, text_, obj = _is(*NUM), _is(str), _is(dict)
WIPE_REFUSED = 259   # ESP_ERR_INVALID_STATE: something of Tor still ran, nothing was wiped or checked (all other figures of the row are 0)
SHAPE = {
    "phase": _dict(("phase",), phase=_is(str, int), ms=num, stored=_or_none(num), blocked=_or_none(_is(int, str))),
    "region": _dict(refused=num, escaped=num, peak=num, peak_boot=num, largest_free=num, stacks=_is(list), tag=text_),
    "region_wipe": _dict(rc=num, intact=_is(int, bool), not_wiped=num, threads_alive=_or_none(num), left_blocks=num, left_bytes=num, why=text_, waited_ms=num),
    "tor_stopped": _dict(rc=num, ms=_or_none(num)),
    "state_last": _dict(ok=_is(bool), since_stop=_or_none(num)),
    "guards_same": _dict(("loaded", "in_use", "primary"), loaded=num, in_use=num, primary=num),
    "tor_ready": _dict(since_start_ms=_or_none(num), res=_or_none(_dict(t_ms=_or_none(num)))),
    "tor_start": _dict(res=_or_none(_dict(internal=_or_none(_list(num))))),
    "dir_saved": _dict(saved=_or_none(_dict(newest_va=_or_none(num), ms=_or_none(num))), res=_or_none(_dict(t_ms=_or_none(num))),
                       compact=_or_none(_dict(saved=_or_none(_dict(ms=_or_none(num)))))),
    "dir_loaded": _dict(loaded=_or_none(_dict(slot=_or_none(num), newest_va=_or_none(num), compact=_or_none(_dict(reason=_or_none(text_))),
                                              rejected=_or_none(_list(lambda x: isinstance(x, list) and len(x) == 2 and isinstance(x[1], str)))))),
    "torstatus": _dict(public=_dict(leak_direct_tcp=num, leak_dns=num, leak_udp=num), unlocked=_dict(dir_age_min=_or_none(num))),
    "xlist": _dict(open=num, live=num, leak_direct_tcp=num, leak_dns=num, leak_udp=num),
    "mem": _dict(internal=lambda v: isinstance(v, list) and len(v) >= 2 and all(num(x) for x in v)),
    "stream_open": lambda r: not r.get("onion") or _dict(("rc", "ms", "at"), rc=num, ms=num, at=num)(r),
    "warmup": _dict(tries=_list(_dict(("rc", "end", "ms"), rc=num, end=num, ms=num))),
    "prof": _dict(reqs=_list(lambda q: isinstance(q, list) and len(q) >= 6 and all(num(x) for x in q[:6])),
                  steps=_list(lambda x: isinstance(x, list) and len(x) == 2 and num(x[1]))),
    "dir_body": _dict(kind=num, ms=num),
    "bootstrapped_tor": _dict(since_start_ms=num),
    "start_work_released": _dict(refresh_held=_is(list)),
    "cons_answer": _dict(("status",), status=num, newer_s=_or_none(num)),
    "refresh_hold": _dict(end=_or_none(text_), waited_ms=_or_none(num)),
    "dir_update_asked": _dict(ms=num),
    "first_connection": _dict(after_ready_ms=num),
    "act": _dict(live_b=_or_none(num)),
    "dispload": _dict(on=_is(bool)),
}


def usable(r):
    ev = r.get("event")
    if not isinstance(ev, str):
        return False
    try:
        return ev not in SHAPE or bool(SHAPE[ev](r))
    except (TypeError, KeyError, IndexError, AttributeError, ValueError):
        return False


def rows(text, bad=None):
    """The rows the readers can use; the others that parse are put into `bad`."""
    for m in HEAD.finditer(text):
        r = decode(text, m.end())
        if isinstance(r, dict) and "event" in r:
            if usable(r):
                yield m.start(), r
            elif bad is not None:
                bad.append(m.start())


# #180: the rows a verdict looks at. A lost `phase` or `tor_failed` row can hide a failure by itself; of the others a later readable
# row of the same kind says what the lost one did (counters only grow, and the last one is the one taken).
EVERY = ("phase", "tor_failed")
LAST = ("region", "region_wipe", "state_last", "guards_same", "tor_stopped", "tor_ready", "dir_loaded", "dir_saved", "torstatus", "xlist")


def growth(values, before):
    """How much a counter grew over `values`, also if it began again at 0 in between."""
    n, last = 0, before
    for v in values:
        n += max(0, v - last) if last is not None and v >= last else (v if last is not None else 0)
        last = v
    return n, last


def one(rx, text, a, b, cast=int):
    m = re.compile(rx).search(text, max(0, a), b)
    return cast(m.group(1)) if m else None


def cut_row(text, ev, at):
    """The deciding facts of a row that two tasks printed into each other: they stand beside the event's name. None: not readable."""
    if ev == "dir_saved":
        line = text.rfind("\n", 0, at)
        head = text[line:at]
        va, ms = one(r'"newest_va":(\d+)', text, at, at + 9000), one(r'"md_raw":\d+,"ms":(\d+)', text, at, at + 9000)
        good = '"compact":{"heap_after"' in head and '"rows":' in head
        return {"event": ev, "_cut": True, "compact": {"saved": {"ms": one(r'"ms":(\d+),"readback_ms"', text, line, at)}} if good else {"error": one(r'"compact":\{"error":"([^"]*)"', text, line, at, str) or "row cut"},
                "saved": {"newest_va": va, "ms": ms}, "res": {"t_ms": one(r'"t_ms":(\d+)', text, at, at + 9000)}}
    if ev == "dir_loaded":
        slot = re.compile(r'"slot":(null|\d+)').search(text, at, at + 1500)
        rej = re.compile(r'"rejected":(\[(?:\[\d+,"[^"]*"\],?)*\])').search(text, at, at + 1500)
        if not slot:
            return None
        return {"event": ev, "_cut": True, "loaded": {"slot": None if slot[1] == "null" else int(slot[1]), "rejected": json.loads(rej[1]) if rej else [], "newest_va": one(r'"newest_va":(\d+)', text, at, at + 1500)}}
    if ev == "tor_ready":
        ms = one(r'"since_start_ms":(\d+)', text, at, at + 6000)
        return {"event": ev, "_cut": True, "since_start_ms": ms, "res": {"t_ms": one(r'"t_ms":(\d+)', text, at, at + 6000)}}
    if ev == "guards_same":
        g = re.compile(r'"in_use":(-?\d),"loaded":(-?\d),"primary":(-?\d)').search(text, at, at + 300)
        return {"event": ev, "_cut": True, "in_use": int(g[1]), "loaded": int(g[2]), "primary": int(g[3])} if g else None
    if ev == "state_last":
        ok = one(r'"ok":(true|false)', text, at - 20, at + 60, str)
        return {"event": ev, "_cut": True, "ok": ok == "true"} if ok else None
    if ev == "tor_stopped":
        m = re.compile(r'"after":"\w+","rc":(-?\d+),"ms":(\d+)').search(text, at, at + 80)
        return {"event": ev, "_cut": True, "rc": int(m[1]), "ms": int(m[2])} if m else None
    return None


CUT = ("dir_saved", "dir_loaded", "tor_ready", "guards_same", "state_last", "tor_stopped", "region_wipe", "stream_open")


class Case:
    """The rows of one piece of the log, by event."""

    def __init__(self, text):
        self.text = text
        self.bad = []
        self.all = list(rows(text, self.bad))
        self.by = {}
        for p, r in self.all:
            self.by.setdefault(r["event"], []).append((p, r))
        self.unread = []
        for ev in CUT:
            at = [m.start() for m in re.finditer(f'"event":"{ev}"', text)]
            have = [p for p, _ in self.by.get(ev, [])]
            for i, a in enumerate(at):
                if '"event":"start_summary"' in text[text.rfind("\n", 0, a) + 1:a]:   # a copy inside the summary of the first start
                    continue
                low = at[i - 1] if i else -1
                if any(low < p <= a for p in have):
                    continue
                r = cut_row(text, ev, a)
                if r:
                    self.by.setdefault(ev, []).append((a, r))
                else:
                    self.unread.append((ev, a))
            if ev in self.by:
                self.by[ev].sort(key=lambda x: x[0])

    def lost(self):
        """#180: the kinds of which a row that could change a verdict could not be read (nor recovered)."""
        out = []
        for ev in EVERY + LAST:
            have = sorted(p for p, _ in self.by.get(ev, []))
            at = [m.start() for m in re.finditer(f'"event":"{ev}"', self.text)]
            for i, a in enumerate(at):
                if '"event":"start_summary"' in self.text[self.text.rfind("\n", 0, a) + 1:a]:
                    continue
                low = at[i - 1] if i else -1
                if not any(low < p <= a for p in have) and (ev in EVERY or not any(p > a for p in have)):
                    out.append(ev)
                    break
        return out

    def get(self, ev, after=0, **eq):
        return [r for p, r in self.by.get(ev, []) if p >= after and all(r.get(k) == v for k, v in eq.items())]

    def first(self, ev, after=0, **eq):
        x = self.get(ev, after, **eq)
        return x[0] if x else None

    def pos(self, ev, **eq):
        return [p for p, r in self.by.get(ev, []) if all(r.get(k) == v for k, v in eq.items())]

    def phases(self, after=0):
        return [(p, r) for p, r in self.by.get("phase", []) if "ms" in r and p >= after]


def stop_facts(c):
    """The last stop in the piece, and the wipe after it."""
    pos = c.pos("tor_stopped")
    if not pos:
        return None
    s = c.get("tor_stopped")[-1]
    wipes = c.get("region_wipe")
    w = wipes[-1] if wipes else {}
    if w.get("rc") == WIPE_REFUSED:   # its other figures are not measured
        w = {"rc": WIPE_REFUSED}
    state = c.get("state_last")
    after = [r for r in c.get("region") if r.get("tag") == "after_wipe"]
    return {"stop_ms": s.get("ms"), "stop_rc": s.get("rc"), "state_ok": state[-1].get("ok") if state else None, "state_writes": state[-1].get("since_stop") if state else None,
            "wipe_rc": w.get("rc"), "intact": w.get("intact"), "not_wiped": w.get("not_wiped"), "threads_alive": w.get("threads_alive"),
            "wipe_refused": sum(x.get("rc") == WIPE_REFUSED for x in wipes), "wipe_why": sorted({x["why"] for x in wipes if x.get("rc") == WIPE_REFUSED and x.get("why")}),
            "left_blocks": w.get("left_blocks"), "left_bytes": w.get("left_bytes"), "largest_after_wipe": after[-1].get("largest_free") if after else None}


def stop_causes(f, load):
    if not f:
        return ["no tor_stopped row"]
    limit, bad = 3000 if load else 2000, []
    if f["stop_rc"] != 0 or f["stop_ms"] is None or f["stop_ms"] > limit:
        bad.append(f"stopped after {f['stop_ms']} ms (limit {limit}, rc {f['stop_rc']})")
    if f["state_ok"] is not True:
        bad.append("last Guard state write not ok" if f["state_ok"] is False else "no row of the last Guard state write")
    if f["wipe_rc"] == WIPE_REFUSED:   # #182: refused to the end, so nothing is known of the heap
        bad.append(f"the wipe was refused {f['wipe_refused']} times and never ran ({', '.join(f['wipe_why']) or 'no reason in this image'})")
    elif f["wipe_rc"] != 0 or f["intact"] not in (1, True) or f["not_wiped"] != 0 or f["threads_alive"]:
        bad.append(f"wipe rc {f['wipe_rc']} intact {f['intact']} not_wiped {f['not_wiped']} threads {f['threads_alive']}")
    return bad


def ready_facts(c, start):
    """READY of the start that begins at `start` in the piece."""
    r = c.first("tor_ready", start)
    ph = {}
    for p, x in c.phases(start):
        ph.setdefault(x["phase"], x["ms"])
    begin = ph.get("guards_load")
    out = {"ready_s": None, "ready_at": None, "online_at": ph.get("ready"), "phases": {}}
    if r:
        at = (r.get("res") or {}).get("t_ms")
        out["ready_at"] = at or ph.get("relay_connect") or ph.get("first_circuit")
        out["ready_s"] = round(r["since_start_ms"] / 1000, 1) if r.get("since_start_ms") is not None else None
    elif "relay_connect" in ph:   # the row was cut beyond repair: the phase after it
        out["ready_at"] = ph["relay_connect"]
    if out["ready_at"] is None:   # both rows mangled: the step of that name in the profile row of the same start
        steps = [ms for pr in c.get("prof", start) for name, ms in pr.get("steps", []) if name == "tor_ready" and (begin is None or ms > begin)]
        b = c.first("bootstrapped_tor", start)
        out["ready_at"] = steps[0] if steps else begin + b["since_start_ms"] if b and begin and "since_start_ms" in b else None
        out["ready_from"] = "prof" if steps else "bootstrapped_tor" if out["ready_at"] else None
    if out["ready_s"] is None and out["ready_at"] and begin:
        out["ready_s"] = round((out["ready_at"] - begin) / 1000, 1)
    seq = [(x["phase"], x["ms"]) for _, x in c.phases(start)]
    for i, (name, ms) in enumerate(seq):
        if name in ("ready", "off"):
            break
        end = seq[i + 1][1] if i + 1 < len(seq) else None
        if end:
            out["phases"][name] = round(out["phases"].get(name, 0) + (end - ms) / 1000, 1)
    out["online_s"] = round((out["online_at"] - out["ready_at"]) / 1000, 1) if out["online_at"] and out["ready_at"] else None
    return out


def windows(c):
    """Board times of the saves, and of the directory work."""
    saves, updates = [], []
    for r in c.get("dir_saved"):
        end = (r.get("res") or {}).get("t_ms")
        ms = ((r.get("saved") or {}).get("ms") or 0) + (((r.get("compact") or {}).get("saved") or {}).get("ms") or 0)
        if end:
            saves.append((end - ms, end))
    ph = [(x["phase"], x["ms"]) for _, x in c.phases()]
    for i, (n, ms) in enumerate(ph):
        if n == "dir_update":
            updates.append((ms, ph[i + 1][1] if i + 1 < len(ph) else ms + 60000))
    return saves, updates


def open_facts(c, start, ready_at):
    """The core's own first onion open after the start: the lab's own early open (`warmup`) has the same relay and circuit and is named apart."""
    opens = [(p, r) for p, r in c.by.get("stream_open", []) if p >= start and r.get("onion") and r.get("purpose") == 0]
    if not opens:
        return None
    iso = opens[0][1].get("iso")
    own = [r for _, r in opens if r.get("iso") == iso and r.get("rc") != -8]
    warm = c.first("warmup", start)
    lab = []
    for t in (warm or {}).get("tries", []):
        near = [r for r in own if r not in lab and r["rc"] == t["rc"] and 0 <= t["end"] - r["at"] <= 200 and abs(t["ms"] - r["ms"]) <= 200]
        if near:
            lab.append(min(near, key=lambda r: abs(t["ms"] - r["ms"])))
    core = [r for r in own if r not in lab]
    if not core:
        return {"tries": 0, "lab_ms": [r["ms"] for r in lab], "lab_rc": [r["rc"] for r in lab]}
    done = next((i for i, r in enumerate(core) if r["rc"] == 0), None)
    used = core[:done + 1] if done is not None else core
    a = used[0]["at"] - used[0]["ms"]
    out = {"tries": len(used), "works": done is not None, "first_rc": RC.get(used[0]["rc"], used[0]["rc"]), "first_ms": used[0]["ms"], "all": [[RC.get(r["rc"], r["rc"]), r["ms"]] for r in used],
           "begin_after_ready_s": round((a - ready_at) / 1000, 1) if ready_at else None, "until_works_s": round((used[-1]["at"] - a) / 1000, 1) if done is not None else None,
           "lab_ms": [r["ms"] for r in lab], "lab_rc": [RC.get(r["rc"], r["rc"]) for r in lab]}
    b = used[-1]["at"]
    saves, updates = windows(c)
    out["beside_save"] = any(s < b and e > a for s, e in saves)
    # The phase shows a refresh only while the relay is online: before that, the consensus requests in the log up to the open's end do.
    p1 = next(p for p, r in opens if r is used[-1])
    p0 = (c.pos("tor_ready", ) or [start])
    p0 = next((p for p in p0 if p >= start), start)
    seg = c.text[p0:p1]
    out["beside_refresh"] = any(s < b and e > a for s, e in updates) or "dirreq path=/tor/status-vote/current" in seg or any(r.get("kind") == 0 for p, r in c.by.get("dir_body", []) if p0 <= p <= p1)
    w = c.first("start_work_released", start)
    out["refresh_waiting"] = bool(w and w.get("refresh_waiting"))
    ok = [r for r in own if r["rc"] == 0]
    if ok:   # the lab's early open and the core's together: from the first one's begin to the first success
        out["either_s"] = round((min(r["at"] for r in ok) - min(r["at"] - r["ms"] for r in own)) / 1000, 1)
    out["beside_microdescs"] = any(r.get("kind") == 2 and a <= r.get("ms", 0) <= b for r in c.get("dir_body"))
    # Which step: the descriptor's request (from the profile row, else its body row); introduction and rendezvous have no row of their own.
    a0 = min([a] + [r["at"] - r["ms"] for r in lab])
    reqs = [q for pr in c.get("prof")[-1:] for q in pr.get("reqs", []) if q[0] == 3 and a0 - 500 <= q[3] <= b]
    body = [r["ms"] for r in c.get("dir_body") if r.get("kind") == 3 and a0 <= r.get("ms", 0) <= b]
    if reqs:
        q = reqs[-1]
        early = q[3] < a
        out["steps"] = {"wait_circuit_s": round((q[3] - a) / 1000, 1), "descriptor_s": round((q[4] + q[5]) / 1000, 1), "intro_rend_s": round((b - q[3] - q[4] - q[5]) / 1000, 1), "descriptor_requests": len(reqs)} if not early else {"descriptor": "asked before by the lab's early open", "rest_s": round((b - max(a, q[3] + q[4] + q[5])) / 1000, 1)}
    elif body:
        out["steps"] = {"to_descriptor_s": round((body[-1] - a) / 1000, 1), "intro_rend_s": round((b - body[-1]) / 1000, 1), "descriptor_requests": len(body)} if body[-1] >= a else {"descriptor": "asked before by the lab's early open", "rest_s": round((b - a) / 1000, 1)}
    out["hs_pool_waits"] = c.text[start:p1].count("Too many preemptive onion service circuits failed")
    return out


def common(c, before):
    """The figures of every case: memory, watchdog, leaks. `before`: the counters at the end of the case before."""
    reg = c.get("region")
    out, now = {}, dict(before or {})
    for k in ("refused", "escaped"):
        out[k], now[k] = growth([r[k] for r in reg if k in r], (before or {}).get(k))
    out["peak"] = max([r.get("peak", 0) for r in reg] or [0]) or None
    out["peak_boot"] = reg[-1].get("peak_boot") if reg else None
    run = [r["largest_free"] for r in reg if r.get("tag") in ("ask", "asked", "tick") and r.get("stacks", [0])[0] and "largest_free" in r]
    out["largest_free_min"] = min(run) if run else None
    mem = [r["internal"] for r in c.get("mem") if "internal" in r]
    out["internal_free_min"] = min((m[0] for m in mem), default=None)
    out["internal_lowest_boot"] = min((m[1] for m in mem), default=None)
    ts = [(r.get("res") or {}).get("internal") for r in c.get("tor_start")]
    out["internal_at_start"] = [t[0] for t in ts if t]
    out["watchdog"] = c.text.count("Task watchdog got triggered")
    st = [r["public"] for r in c.get("torstatus") if "public" in r] + c.get("xlist")
    out["leaks"] = [max((s.get(k, 0) for s in st), default=None) for k in ("leak_direct_tcp", "leak_dns", "leak_udp")]
    out["blocked"] = sorted({r.get("blocked") for _, r in c.phases() if r["phase"] == "blocked"})
    out["reconnecting"] = sum(1 for _, r in c.phases() if r["phase"] == "reconnecting")
    return out, now


def integrity(c):
    bad = []
    if "CORRUPT HEAP" in c.text:
        bad.append("heap corruption")
    if any(w.get("intact") in (0, False) and w.get("rc") != WIPE_REFUSED for w in c.get("region_wipe")):   # #182: only a wipe that ran
        bad.append("wipe not intact")
    for r in c.get("dir_loaded"):
        for slot, why in (r.get("loaded") or {}).get("rejected") or []:
            if not why.startswith(HARMLESS):
                bad.append(f"stored directory refused: {why}")
        x = ((r.get("loaded") or {}).get("compact") or {}).get("reason")
        if x:
            bad.append(f"compact file refused: {x}")
    return bad


def dir_va(status, utc_s):
    """The valid-after hour of the directory in use, from its age in the status row."""
    age = (status.get("unlocked") or {}).get("dir_age_min", -1)
    return None if not isinstance(age, int) or age < 0 or age > 20000 else round((utc_s - age * 60) / 3600) * 3600


def saved_ok(r):
    s, k = r.get("saved") or {}, r.get("compact")
    return bool(s.get("newest_va")) and not s.get("error") and isinstance(k, dict) and not k.get("error") and bool(k.get("saved"))


def judge(meta, text, before=None, after_text=""):
    """One case: its facts, its verdict and the causes. `after_text`: the log behind it (the next start's Guards)."""
    c = Case(text)
    out, counters = common(c, before)
    kind, load = meta["kind"], meta.get("load", False)
    bad, invalid = [], list(meta.get("invalid", []))
    out["integrity"] = integrity(c)
    out["unread"] = c.unread
    if PANIC.search(text) or meta.get("unexpected_boot"):
        bad.append("panic or reset")
    if out["refused"]:
        bad.append(f"{out['refused']} refused")
    if out["escaped"]:
        bad.append(f"{out['escaped']} escaped")
    if kind in ("cycle", "cold", "warm"):
        starts = c.pos("tor_start") or [m.start() for m in re.finditer('"event":"tor_start"', text)]
        stops = c.pos("tor_stopped")
        begin = (next((p for p in starts if stops and p > stops[0]), None) if kind == "cycle" else starts[0] if starts else None)
        if begin is None and kind == "cycle" and stops:
            begin = stops[0]
        begin = begin or 0
        rd = ready_facts(c, begin)
        out.update({k: rd[k] for k in ("ready_s", "online_s", "phases")})
        if kind != "cycle":   # rows from before the start belong to the session (or the boot) before
            out["peak"] = max([r.get("peak", 0) for p, r in c.by.get("region", []) if p >= begin] or [0]) or None
        out["open"] = open_facts(c, begin, rd["ready_at"])
        if rd["ready_s"] is None or rd["ready_s"] > 600:
            bad.append(f"READY after {rd['ready_s']} s" if rd["ready_s"] else "no READY")
        if kind != "cycle":
            if out["blocked"]:
                bad.append(f"BLOCKED {out['blocked']}")
            rp = (c.pos("tor_ready") or [len(text)])[0]
            again = len([p for p in starts if p > begin and p < rp]) + c.text[:rp].count(RESTART) + len(c.get("tor_failed"))
            if again:
                bad.append(f"the start was retried ({again})")
        dl = c.first("dir_loaded", begin)
        out["loaded_slot"] = (dl.get("loaded") or {}).get("slot", "?") if dl else "?"
        g = c.first("guards_same", begin)
        out["guards_here"] = [g.get(k) for k in ("loaded", "in_use", "primary")] if g else None
    if kind == "cold":
        dl = c.first("dir_loaded")
        slot = (dl.get("loaded") or {}).get("slot") if dl else None
        ph = [r["phase"] for _, r in c.phases()]
        stored = [r.get("stored") for _, r in c.phases() if r["phase"] == "dir_consensus"]
        cold = slot is None and (dl is not None and "loaded" in dl or ("dir_stored" not in ph and stored[:1] == [0]))
        out["cold_proof"] = "dir_loaded names no slot" if dl and slot is None else "phase dir_consensus with stored 0" if cold else None
        if not cold and not invalid:
            invalid.append("no proof of a cold start" if slot is None else f"a stored directory was loaded (slot {slot})")
        sv = c.get("dir_saved")
        good = [r for r in sv if saved_ok(r)]
        out["save"] = [bool(good), (good[-1]["saved"].get("ms"), good[-1]["compact"]["saved"].get("ms")) if good else [str((r.get("compact") or {}).get("error"))[:60] for r in sv]]
        if good and rd["ready_at"] and (good[0].get("res") or {}).get("t_ms"):
            out["save_after_ready_s"] = round((good[0]["res"]["t_ms"] - rd["ready_at"]) / 1000)
        if not good:
            bad.append("save not complete")
    if kind == "refresh":
        asked = meta.get("asked", False)
        va0, va1 = meta.get("va_before"), meta.get("va_after")
        good = [r for r in c.get("dir_saved") if saved_ok(r) and va1 and r["saved"]["newest_va"] >= va1]
        out["va_step_h"] = (va1 - va0) // 3600 if va0 and va1 else None
        out["save"] = [bool(good), (good[-1]["saved"].get("ms"), good[-1]["compact"]["saved"].get("ms")) if good else []]
        lost = [r["phase"] for _, r in c.phases() if r["phase"] in START_PHASES | {"off", "link_lost", "blocked"}]
        if out["blocked"]:
            bad.append(f"BLOCKED {out['blocked']}")
        elif lost:
            bad.append(f"READY not kept: {lost[:3]}")
        if not asked or (meta.get("nothing_newer") and not (va0 and va1 and va1 > va0)):
            out["not_due"] = meta.get("nothing_newer") or "not asked"
        elif not (va0 and va1 and va1 > va0):
            bad.append("no newer directory in use")
        elif not good:
            bad.append("the newer directory was not saved")
        out["request_errors"] = text.count("error while downloading")
    if kind in ("cycle", "cold", "stop"):
        piece = c
        if kind == "cycle":   # its stop is before its start
            piece = Case(text[:begin]) if begin else c
        f = stop_facts(piece)
        out.update(f or {})
        bad += stop_causes(f, load)
        g = Case(text[begin:]).first("guards_same") if kind == "cycle" else Case(after_text).first("guards_same") if after_text else None
        out["guards"] = [g.get(k) for k in ("loaded", "in_use", "primary")] if g else None
        if g and 0 in out["guards"]:
            bad.append(f"Guards not the same {out['guards']}")
        if kind == "cycle" and not g and rd["ready_s"]:
            bad.append("no row that compares the Guards")
    out["verdict"] = "INVALID" if invalid else "NOT DUE" if out.get("not_due") and not bad else "NOT CLEAN" if bad else "CLEAN"
    out["causes"] = invalid or bad
    if invalid and bad:
        out["also"] = bad
    return out, counters


# ---------------------------------------------------------------- the run

def invalid(why):
    """#180: a case the runner or its reader failed on: nothing of it is judged."""
    return {"verdict": "INVALID", "causes": [why], "integrity": [], "refused": 0, "escaped": 0, "watchdog": 0, "leaks": [None] * 3,
            "internal_at_start": []}


def load_cases(root):
    metas = [json.loads(x) for x in (root / "cases.jsonl").read_text().splitlines() if x.strip()]
    logs, out, before = {}, [], None
    for i, m in enumerate(metas):
        t = logs.setdefault(m["run"], (root / "runs" / m["run"] / "device.uart").read_bytes().decode("latin1") if m["run"] not in logs else None)
        nxt = metas[i + 1]["log"] if i + 1 < len(metas) and metas[i + 1]["run"] == m["run"] else [m["log"][1], m["log"][1]]
        if m.get("fresh_boot"):
            before = {"refused": 0, "escaped": 0}
        try:
            facts, before = judge(m, t[m["log"][0]:m["log"][1]], before, t[nxt[0]:nxt[1]])
        except Exception as e:  # noqa: BLE001 - one unreadable case must not lose the others
            facts = invalid(f"fault of the runner: the reader raised {type(e).__name__}")
        out.append((m, facts))
    return out


def med(v):
    v = [x for x in v if x is not None]
    return (statistics.median(v), max(v), len(v)) if v else (None, None, 0)


def slope(v):
    """Growth per start: least squares over the values in order."""
    v = [x for x in v if x is not None]
    if len(v) < 3:
        return None
    n, mx, my = len(v), (len(v) - 1) / 2, sum(v) / len(v)
    return round(sum((i - mx) * (y - my) for i, y in enumerate(v)) / sum((i - mx) ** 2 for i in range(n)), 2)


def summary(root, show):
    cs = load_cases(root)
    print("| Case | Load | Clean | Not clean | Invalid | Not due |\n| --- | --- | --- | --- | --- | --- |")
    for kind in ("cold", "refresh", "cycle", "warm", "stop"):
        for load in (False, True):
            v = [f["verdict"] for m, f in cs if m["kind"] == kind and bool(m.get("load")) == load]
            if v:
                name = kind if kind in ("cold", "refresh", "cycle") else f"connector: {kind}"
                print(f"| {name} | {'yes' if load else 'no'} | " + " | ".join(str(v.count(x)) for x in ("CLEAN", "NOT CLEAN", "INVALID", "NOT DUE")) + " |")
    print("\nNot clean or invalid:")
    for m, f in cs:
        if f["verdict"] in ("NOT CLEAN", "INVALID"):
            print(f"- {m['n']} {m['kind']} block {m['block']} load {int(bool(m.get('load')))} {f['verdict']}: {'; '.join(map(str, f['causes']))}")
    for load in (False, True):
        sel = [(m, f) for m, f in cs if bool(m.get("load")) == load]
        for name, kinds in (("cold", ("cold",)), ("stored directory", ("cycle", "warm"))):
            r = med([f.get("ready_s") for m, f in sel if m["kind"] in kinds])
            op = [f["open"] for m, f in sel if m["kind"] in kinds and f.get("open") and f["open"].get("tries")]
            u, d = med([o["until_works_s"] for o in op]), med([o["first_ms"] / 1000 for o in op])
            print(f"load {int(load)}, {name}: READY median {r[0]} s, slowest {r[1]} s (n {r[2]}); first onion open: {len(op)} seen, first try failed {sum(o['first_rc'] != 'ok' for o in op)}, "
                  f"never worked {sum(not o['works'] for o in op)}, until it works median {u[0]} s, slowest {u[1]} s; first try median {d[0]} s, slowest {d[1]} s")
        s = med([f.get("stop_ms") for m, f in sel])
        print(f"load {int(load)}: stops {s[2]}, median {s[0]} ms, slowest {s[1]} ms")
    f_all = [f for _, f in cs]
    print("peak", max([f["peak"] or 0 for f in f_all] or [0]), "refused", sum(f["refused"] for f in f_all), "escaped", sum(f["escaped"] for f in f_all),
          "watchdog", sum(f["watchdog"] for f in f_all), "leaks", [max([f["leaks"][i] or 0 for f in f_all] or [0]) for i in range(3)], "integrity", sum(len(f["integrity"]) for f in f_all))
    for name, vals in (("left_blocks", [f.get("left_blocks") for f in f_all]), ("left_bytes", [f.get("left_bytes") for f in f_all]),
                       ("internal RAM at a start", [x for f in f_all for x in f["internal_at_start"]])):
        v = [x for x in vals if x is not None]
        if v:
            print(f"{name}: first {v[0]}, last {v[-1]}, lowest {min(v)}, highest {max(v)}, per start {slope(v)} (n {len(v)})")
    if show:
        for m, f in cs:
            print(json.dumps({"n": m["n"], "kind": m["kind"], "block": m["block"], "load": m.get("load"), "streams": m.get("streams"), **f}))


def old(root, runs):
    """#172's logs: a piece from every stop to the next one is a cycle (stop, wipe, start) if a start follows."""
    for run in runs:
        t = (root / "runs" / run / "device.uart").read_bytes().decode("latin1")
        c = Case(t)
        cut = [t.rfind('"event":"tor_stopping"', 0, p) if t.rfind('"event":"tor_stopping"', max(0, p - 12000), p) >= 0 else max(0, p - 3000) for p in c.pos("tor_stopped")] + [len(t)]
        loads = [(p, r.get("on")) for p, r in c.by.get("dispload", [])]
        print("==", run, len(cut) - 1, "stops")
        for a, b in zip(cut, cut[1:]):
            stop = next(p for p in c.pos("tor_stopped") if p >= a)
            load = bool([on for p, on in loads if p < stop][-1:] == [True])
            f, _ = judge({"kind": "cycle", "load": load}, t[max(0, a - 200):b], {"refused": 0, "escaped": 0})
            print(json.dumps({k: f.get(k) for k in ("verdict", "causes", "stop_ms", "state_ok", "guards", "ready_s", "left_blocks", "left_bytes", "peak", "refused")} | {"load": load, "open": f.get("open")}))


if __name__ == "__main__":
    if sys.argv[1] == "--old":
        old(Path(sys.argv[2]), sys.argv[3:])
    else:
        summary(Path(sys.argv[1]), "--cases" in sys.argv)
