"""#145 (LAB ONLY): the activity labels of r145a and the save gate, from a desk capture.

Prints, per row tag, the newest `SG145 act` row of each activity (requests, KiB, live
blocks / bytes, peak, held at the region's peak, refusals and the largest refused size)
and `SG145 act_misc` (blocks not followed, frees of older blocks, the last refused
requests with their activity); after a `region_wipe` the live figures are what that
start left, by activity. Then every `dir_save_deferred` row of the #145 gate (reason,
directories alive, free / largest, need) and the saved rows' `deferred_145`. Sizes,
counts, times and activity names only; the capture stays private.

  python -B labels145.py PRIVATE/runs/RUN/capture.txt [more captures]
"""
import json
import sys


def rows(paths):
    for p in paths:
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                i = line.find("{")
                if i < 0:
                    continue
                try:
                    yield line[:i].strip().split(" ")[-1], json.loads(line[i:])
                except ValueError:
                    continue


def main(paths):
    acts, misc, gate, saved = {}, {}, [], []
    order = []
    for pfx, r in rows(paths):
        ev = r.get("event")
        if pfx == "SG145" and ev == "act":
            tag = r.get("tag", "?")
            if tag not in acts:
                acts[tag] = {}
                order.append(tag)
            acts[tag][r["act"]] = r
        elif pfx == "SG145" and ev == "act_misc":
            misc[r.get("tag", "?")] = r
        elif ev == "dir_save_deferred" and "deferred_145" in r:
            gate.append(r)
        elif ev == "dir_saved" or ("deferred_145" in r and ev != "dir_save_deferred"):
            saved.append(r)
    for tag in order:
        print(f"[{tag}]")
        print(f"  {'activity':14} {'req':>8} {'KiB':>9} {'live_n':>7} {'live_b':>9} {'peak_b':>9} {'at_peak':>9} {'refused':>7} {'max':>8}")
        for a, r in sorted(acts[tag].items(), key=lambda kv: -kv[1].get("live_b", 0)):
            print(f"  {a:14} {r['req']:>8} {r['kib']:>9} {r['live_n']:>7} {r['live_b']:>9} {r['peak_b']:>9} "
                  f"{r['at_peak_b']:>9} {r['refused']:>7} {r['refused_max']:>8}")
        m = misc.get(tag)
        if m:
            print(f"  lost {m['lost']} unknown_free {m['unknown_free']} refusals {m['refusals']} last {m['last']}")
    print(f"save gate: {len(gate)} deferred rows")
    for r in gate:
        print(f"  {r.get('reason')}: dirs_live {r.get('dirs_live')} psram {r.get('psram')} need {r.get('need')} "
              f"deferred_145 {r.get('deferred_145')}")
    for r in saved:
        if "deferred_145" in r:
            print(f"  saved after deferred_145 {r['deferred_145']}, dirs_live {r.get('dirs_live')}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
