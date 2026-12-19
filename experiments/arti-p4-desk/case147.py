"""#147 (LAB ONLY): the per-case figures of the #147 report from sum147.py's JSON and the capture.

  python -B case147.py SUM.json PRIVATE/runs/RUN/device.uart
Prints region peak (margin to 8,000,000 B), largest free block lowest, refused and escapes, rust_outside,
stacks outside, foreign (exact rows), READY, saves, dir_save_deferred (count, longest), internal RAM lowest,
task-watchdog reports, card-file peak, the last refused requests with their activity, and per activity its
peak and live bytes at the region's peak. Sizes, counts, times and activity names only.
"""
import json
import sys


def main(sumf, uart):
    d = json.load(open(sumf))
    r = d["r131"][0]
    boots = d["boots"]
    print("boots", len(boots), "ready_ms", [b.get("ready_ms") for b in boots])
    print("region peak", r["peak_boot"], "margin", 8000000 - r["peak_boot"], "largest_free_lowest", r["largest_free_lowest"])
    print("refused", r["refused"], r["refused_size"], "escaped", r["escaped"], "rust_outside_max", r["rust_outside_max"],
          "stacks_outside_max", r["stacks_outside_max"], "foreign_max", r["foreign_max"])
    r133 = d.get("r133") or [x.get("r133") for x in d.get("r131", [])]
    print("foreign exact nonzero", r.get("r133", {}).get("foreign_exact_nonzero"), "inexact rows", r.get("r133", {}).get("inexact_rows"))
    print("internal_lowest", r["internal_lowest"], "task_wdt", r["task_wdt"], "cardfiles_peak", r["cardfiles_peak"])
    for b in boots:
        for s in b.get("saves", []):
            print("save at ms", s.get("ms"), "save_ms", s.get("save_ms"), "internal", s.get("internal"))
    acts, last, deferred, saved = {}, None, [], []
    for line in open(uart, encoding="utf-8", errors="replace"):
        i = line.find("{")
        if i < 0:
            continue
        try:
            x = json.loads(line[i:])
        except ValueError:
            continue
        ev = x.get("event")
        if ev == "act":
            a = acts.setdefault(x["act"], [0, 0, 0, 0])
            a[0] = max(a[0], x["peak_b"])
            a[1] = max(a[1], x["at_peak_b"])
            a[2] = max(a[2], x["refused"])
            a[3] = max(a[3], x["refused_max"])
        elif ev == "act_misc" and x.get("last"):
            last = x["last"]
        elif ev == "dir_save_deferred":
            deferred.append((x.get("ms"), x.get("reason"), x.get("dirs_live"), x.get("deferred_145")))
        elif ev == "dir_saved":
            saved.append((x.get("ms"), x.get("deferred_145")))
    print("last refused", last)
    for k, v in sorted(acts.items(), key=lambda kv: -kv[1][0]):
        print(f"  act {k:13} peak {v[0]:>9} at_peak_max {v[1]:>9} refused {v[2]} max {v[3]}")
    print("dir_save_deferred rows", len(deferred), deferred[:3], "...", deferred[-2:])
    print("dir_saved rows", saved)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
