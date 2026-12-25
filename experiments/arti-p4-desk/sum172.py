"""#172 (LAB ONLY): the series as one table: per stop its time, `state_last` (flash writes made since the stop, or FAILED), the wipe check and whether the
start after it used the same Guards (loaded as left / the Guard in use / the primary Guards: 1 same, 0 not same, -1 nothing to compare).
  python -B sum172.py PRIVATE GROUP=RUN [GROUP=RUN ...]   in the order they ran; GROUP: aim, cold, load, idle, cycles.
Then the totals of all runs: region peak, refused, escapes, internal RAM, exits by result code, leak counters, saves and refreshes.
Counts, times and phase names only."""
import json
import re
import sys
from collections import OrderedDict
from pathlib import Path
import sum168
from sum170 import NAME


def totals(run, t):
    """One line per run: what the archive's conditions ask for."""
    n = lambda k: [int(x) for x in re.findall(r'"%s":(\d+)' % k, t)]
    c = OrderedDict()
    for _, r in sum168.rows(t):
        ev = r["event"]
        if ev in ("dir_saved", "dir_save_cancelled", "dir_save_error", "dir_save_deferred", "update", "tor_ready", "save_slot_done"):
            c[ev] = c.get(ev, 0) + 1
        elif ev == "xopen":
            k = f"xopen rc {r['rc']}"
            c[k] = c.get(k, 0) + 1
    for ev in ("dir_saved", "save_slot_done"):   # from the text: some long rows are broken by another task's line
        c[ev] = t.count(f'"event":"{ev}"')
    c["compact_stopped"] = t.count('"compact":{"error":"stopped"}')
    reg = [r for _, r in sum168.rows(t) if r["event"] == "region"]
    leaks = {k: max(n(k) or [0]) for k in ("leak_direct_tcp", "leak_dns", "leak_udp")}
    ram = [r["internal"][0] for _, r in sum168.rows(t) if r["event"] == "phase" and "internal" in r]
    print(run, json.dumps({"peak": max([r["peak"] for r in reg] or [0]), "refused": max([r["refused"] for r in reg] or [0]), "escaped": max([r["escaped"] for r in reg] or [0]),
                           "internal_free": [min(ram), max(ram)] if ram else None, "watchdog": t.count("task_wdt: Task watchdog got triggered"), **leaks, **c}))


def main():
    root, groups, bad, stops, cur = Path(sys.argv[1]), OrderedDict(), [], [], None
    for a in sys.argv[2:]:
        kind, run = a.split("=")
        t = (root / "runs" / run / "device.uart").read_bytes().decode("latin1")
        last, wipe, first, state = {}, {}, kind == "cold", None
        for _, r in sum168.rows(t):
            ev = r["event"]
            if ev == "tor_stopped":
                last = r
            elif ev == "state_last":
                state = r.get("since_stop") if r.get("ok") else "FAILED"
            elif ev == "guards_same":
                if stops:
                    stops[-1]["same"].append((r["at"], r["loaded"], r["in_use"], r["primary"]))
                if 0 in (r["loaded"], r["in_use"], r["primary"]):
                    bad.append((run, r))
            elif ev == "region_wipe":
                wipe = r
                if r.get("rc") or r.get("not_wiped") or r.get("threads_alive") or r.get("intact") not in (None, 1, True):
                    bad.append((run, {k: r.get(k) for k in ("rc", "not_wiped", "intact", "threads_alive")}))
            elif ev in ("stop_at", "arena_restart"):
                w = r.get("where")
                g = {"load": "random, load", "idle": "random, no load", "cycles": "cycle, no load"}.get(kind) or NAME.get(w, w)
                if first and w == "@slot":
                    g = "first save after a cold start"
                x = {"g": g, "ms": r.get("stopped_ms") or last.get("ms"), "gap": last.get("after_stop_return_ms"), "n": r.get("n"), "phase": r.get("phase"), "run": run,
                     "wipe": r.get("wipe_rc", wipe.get("rc")), "state": state, "same": [], "ran": r.get("ran_at_stop") or []}
                state = None
                stops.append(x)
                groups.setdefault(g, []).append(x)
            elif ev in ("stop_at_missed", "stop_at_left", "tor_failed", "start_ceiling_exceeded", "dir_save_error", "state_failed"):
                bad.append((run, {k: v for k, v in r.items() if k in ("event", "phase", "ran_ms", "reason", "rc", "error")}))
        for w in ("Guru Meditation", "stack overflow", "rst:0x", '"event":"phase","phase":"blocked"', '"ok":false,"event":"state_last"', '"event":"state_last","ok":false'):
            if (n := t.count(w)):
                bad.append((run, w, n))
        totals(run, t)
    late = 0
    for g, v in groups.items():
        ok = sum(x["ms"] is not None and x["ms"] <= 2000 for x in v)
        late += len(v) - ok
        print(f"{g}: {ok} of {len(v)} within 2 s, slowest {max(x['ms'] or 0 for x in v)} ms")
        for x in v:
            print(f"   {x['ms']} ms gap {x['gap']} n {x['n']} in {x['phase']} state {x['state']} wipe {x['wipe']} next {x['same'][-1:] or '-'} {x['run']}",
                  "  <-- LATE " + json.dumps(x["ran"])[:260] if not x["ms"] or x["ms"] > 2000 else "")
    print("all:", len(stops), "stops,", late, "late;", "no comparison after:", sum(not x["same"] for x in stops), "; odd rows:")
    for b in bad:
        print("  ", json.dumps(b)[:300])


if __name__ == "__main__":
    main()
