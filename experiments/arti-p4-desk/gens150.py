"""#150 (LAB ONLY): after each stop, the region's live blocks by the start that made them.

Reads the `SG150 gen` / `gen_misc` rows (r150a, CONFIG_SIMPLEGO_TOR_GENS_150) and the
`tor_thread_end` rows' `chan_log` (records of the channel log dropped at the stop).
Per wipe: the start now, blocks and bytes per earlier start (age = now - gen) and per
activity, and the frees of earlier starts' blocks. Sizes, counts and activity names only;
the capture stays private.

  python -B gens150.py PRIVATE/runs/RUN/device.uart
"""
import json
import sys
from collections import defaultdict


def rows(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            i = line.find("{")
            if i < 0:
                continue
            try:
                yield json.loads(line[i:])
            except ValueError:
                continue


def main(path):
    groups, chan_log = [], None
    for r in rows(path):
        ev = r.get("event")
        if ev == "tor_thread_end":
            chan_log = r.get("chan_log")
        elif ev == "gen":
            groups.append(r)
        elif ev == "gen_misc":
            now = r["now"]
            by_age = defaultdict(lambda: [0, 0])
            by_act = defaultdict(lambda: [0, 0])
            for g in groups:
                age = now - g["gen"]
                by_age[age][0] += g["n"]
                by_age[age][1] += g["bytes"]
                if age > 0:
                    by_act[g["act"]][0] += g["n"]
                    by_act[g["act"]][1] += g["bytes"]
            print(json.dumps({"tag": r.get("tag"), "now": now, "live": r.get("live"), "old_free": r.get("old_free"),
                              "not_listed": r.get("not_listed"), "chan_log_dropped": chan_log,
                              "by_age": {a: by_age[a] for a in sorted(by_age)},
                              "earlier_starts_by_act": dict(sorted(by_act.items()))}))
            groups, chan_log = [], None


if __name__ == "__main__":
    main(sys.argv[1])
