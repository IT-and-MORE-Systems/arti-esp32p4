"""#171 (LAB ONLY): the series as one table: per stop its time, `state_last` (flash writes made, or FAILED), the wipe check and whether the
start after it used the same Guards (loaded as left / the Guard in use / the primary Guards: 1 same, 0 not same, -1 nothing to compare).
  python -B sum171.py PRIVATE GROUP=RUN [GROUP=RUN ...]   in the order they ran; GROUP: aim, cold, load, idle, cycles
Counts, times and phase names only."""
import json
import re
import sys
from collections import OrderedDict
from pathlib import Path
import sum168
from sum170 import NAME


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
                state = r.get("writes") if r.get("ok") else "FAILED"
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
