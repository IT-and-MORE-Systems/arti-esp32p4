"""#170 (LAB ONLY): the counted series as one table: every stop with its time, per group how many within 2 s and the slowest.
  python -B sum170.py PRIVATE GROUP=RUN [GROUP=RUN ...]   GROUP: aim (grouped by place), load, idle, cycles
Counts, times and phase names only."""
import json
import sys
from collections import OrderedDict
from pathlib import Path
import sum168

NAME = {"@slot": "save, slot part", "@compact": "save, compact part", "@snap_sort": "save, snapshot sort"}


def main():
    root, groups, bad = Path(sys.argv[1]), OrderedDict(), []
    for a in sys.argv[2:]:
        kind, run = a.split("=")
        t = (root / "runs" / run / "device.uart").read_bytes().decode("latin1")
        last, wipe, first = {}, {}, kind == "cold"
        for _, r in sum168.rows(t):
            ev = r["event"]
            if ev == "tor_stopped":
                last = r
            elif ev == "region_wipe":
                wipe = r
                if r.get("rc") or r.get("not_wiped") or r.get("threads_alive") or r.get("intact") not in (None, 1, True):
                    bad.append((run, {k: r.get(k) for k in ("rc", "not_wiped", "intact", "threads_alive")}))
            elif ev in ("stop_at", "arena_restart"):
                w = r.get("where")
                g = {"load": "random, load", "idle": "random, no load", "cycles": "cycle, no load"}.get(kind) or NAME.get(w, w)
                if first and w == "@slot":
                    g = "first save after a cold start"
                ms = r.get("stopped_ms") or last.get("ms")
                ran = r.get("ran_at_stop") or []
                groups.setdefault(g, []).append((ms, r.get("n"), r.get("phase"), run, r.get("wipe_rc", wipe.get("rc")), ran))
            elif ev in ("stop_at_missed", "stop_at_left", "tor_failed", "start_ceiling_exceeded"):
                bad.append((run, {k: v for k, v in r.items() if k in ("event", "phase", "ran_ms", "reason", "rc")}))
    n = late = 0
    for g, v in groups.items():
        times = [x[0] for x in v]
        ok = sum(x is not None and x <= 2000 for x in times)
        n += len(v); late += len(v) - ok
        print(f"{g}: {ok} of {len(v)} within 2 s, slowest {max(x or 0 for x in times)} ms")
        for x in v:
            print("   ", x[0], "ms  n", x[1], " in", x[2], " wipe", x[4], x[3], "  <-- LATE" if not x[0] or x[0] > 2000 else "", json.dumps(x[5])[:260] if not x[0] or x[0] > 2000 else "")
    print("all:", n, "stops,", late, "late;", "odd rows:", json.dumps(bad))


if __name__ == "__main__":
    main()
