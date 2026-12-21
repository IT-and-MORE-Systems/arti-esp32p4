"""#162 (LAB ONLY): one line per boot of a run for the report: region peak/margin, refused, escapes, rust_outside, foreign
verdict, READY, saves, stops (rc, ms), tor_stopped ms, wipes (largest free), internal lowest, task_wdt, encodings. Numbers only.
  python -B digest162.py RUN_DIR [RUN_DIR ...]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sum159  # noqa: E402


def starts(path):
    """per `dir_loaded` row (dir_consensus time of each start): the last region row before it (used, blocks, largest free) and
    the row's own heap/blocks; per `region_wipe` row: the first region row after it (largest free after the wipe)."""
    import re
    t = path.read_text(encoding="utf-8", errors="replace")
    reg = [(m.start(), m) for m in re.finditer(r'"event":"region","tag":"[a-z_]*","ms":(\d+),"len":\d+,"used":(\d+),"peak":\d+,"peak_boot":\d+,"largest_free":(\d+),"blocks":(\d+)', t)]
    out = []
    for m in re.finditer(r'"event":"(dir_loaded|region_wipe)"', t):
        before = [r for r in reg if r[0] < m.start()][-1:]
        after = [r for r in reg if r[0] > m.start()][:1]
        if m.group(1) == "dir_loaded":
            seg = t[m.start():m.start() + 6000]
            h, b = re.search(r'"heap":(\d+)', seg), re.search(r'"blocks":(\d+)', seg)
            out.append({"at": "dir_loaded", "region_before": [int(x) for x in before[0][1].group(2, 4, 3)] if before else None,
                        "heap": h and int(h.group(1)), "blocks": b and int(b.group(1))})
        else:
            out.append({"at": "wipe", "region_after": [int(x) for x in after[0][1].group(2, 4, 3)] if after else None})
    return out


def main():
    for arg in sys.argv[1:]:
        run = Path(arg)
        for i, b in enumerate(sum159.rows131(run / "device.uart")):
            r159 = sum159.rows159(run / "device.uart")
            e = r159[i] if i < len(r159) else {}
            r155 = sum159.rows155(run / "device.uart")
            r155 = r155[i] if i < len(r155) else {}
            r156 = sum159.rows156(run / "device.uart")
            r156 = r156[i] if i < len(r156) else []
            d = {"run": run.name, "boot": i, "peak": b["peak_boot"], "margin": 8000000 - b["peak_boot"],
                 "refused": b["refused"], "refused_size": b["refused_size"], "escaped": b["escaped"],
                 "escaped_bytes": b["escaped_bytes"], "rust_outside_max": b["rust_outside_max"],
                 "foreign": b["r133"].get("foreign_verdict"), "largest_free_lowest": b["largest_free_lowest"],
                 "internal_lowest": b["internal_lowest"], "task_wdt": b["task_wdt"], "overflow": b["overflow"],
                 "blocked": b["blocked"], "events": b["events"],
                 "ready_ms": [p[1] for p in b["phases"] if p[0] == "ready"],
                 "stops": [[s.get("ms"), s.get("rc"), s.get("steps") and s["steps"][-1]] for s in r155.get("tor_stop", [])],
                 "stopped": [[s.get("after"), s.get("rc"), s.get("ms"), s.get("after_stop_return_ms"), s.get("running")] for s in r156],
                 "wipes": [[w.get("rc"), w.get("free_blocks"), w.get("left_blocks"), w.get("left_bytes"), w.get("not_wiped"), w.get("intact")] for w in e.get("wipe", [])],
                 "saved": [[(s.get("saved") or {}).get("generation"), (s.get("saved") or {}).get("slot"), (s.get("saved") or {}).get("ms"),
                            (s.get("compact") or {}).get("error") if isinstance(s.get("compact"), dict) else None]
                           for s in r155.get("dir_saved", [])],
                 "cancelled": len(r155.get("dir_save_cancelled", [])),
                 "loaded": [[l.get("generation"), l.get("slot"), l.get("rejected"), l.get("compact"),
                             (l.get("region_row_before") or None)] for l in e.get("loaded", [])]}
            print(json.dumps(d))
        print(json.dumps({"run": run.name, "starts_used_blocks_largest": starts(run / "device.uart")}))


main()
