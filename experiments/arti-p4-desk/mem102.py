"""#102 (LAB ONLY): the memory budget of one run, from its private capture.

  python -B mem102.py PRIVATE/runs/RUN [...]  -> JSON on stdout

Reads the board's memory rows (only the last boot of a capture):
  SG92 mem     free internal RAM and PSRAM (now, lowest, largest block), the
               Tor heap (Rust: now, peak, phase peak)
  SG102 mem2   PSRAM and internal heap totals, the core's tracked heap (sg_mem:
               now, peak, blocks)                                    (#102)
  SG82 mem_tor the Tor side: Rust heap, C heap of the archive, large blocks,
               the 10 largest live blocks at the peak with their step (#102)
  SG102 stacks every task: lowest free stack bytes, PSRAM or internal, priority
and the phases. Per phase (the SG96 phase in force at the row) it gives the
largest Tor heap, the lowest free PSRAM and internal RAM, the smallest largest
PSRAM block; at the PSRAM low point the split into Tor (Rust and C), the core
and everything else. Counts only.
"""
import json
import sys
from pathlib import Path


def rows(folder):
    lines = (Path(folder) / "device.uart").read_bytes().decode("utf-8", "replace").splitlines()
    boots = [i for i, line in enumerate(lines) if line.startswith('SG27 {"event":"boot"')]
    if boots:
        lines = lines[boots[-1]:]
    for line in lines:
        i = line.find("{")
        if i < 0 or '"event"' not in line:
            continue
        try:
            yield json.loads(line[i:])
        except ValueError:
            continue


def run(folder):
    phase, phase_ms = "boot", 0
    per = {}
    samples = []
    last2, lasttor, stacks = None, None, None
    peak_top = None
    for r in rows(folder):
        ev = r.get("event")
        if ev == "phase" and "phase" in r and isinstance(r.get("phase"), str):
            phase, phase_ms = r["phase"], r["ms"]
        elif ev == "mem2":
            last2 = r
        elif ev == "mem_tor":
            lasttor = r
            if r.get("peak_top"):
                peak_top = {"level": r.get("peak_top_level"), "top": r["peak_top"], "untracked": r.get("large_untracked")}
        elif ev == "stacks":
            stacks = r
        elif ev == "mem" and "psram" in r:
            ps_free, ps_min, ps_big = r["psram"]
            in_free, in_min, in_big = r["internal"]
            tor_now, tor_peak = r["tor_heap"][0], r["tor_heap"][1]
            s = {"phase": phase, "s": r.get("s"), "tag": r.get("tag"), "psram_free": ps_free, "psram_min": ps_min,
                 "psram_largest": ps_big, "internal_free": in_free, "internal_min": in_min, "tor_heap": tor_now,
                 "tor_heap_peak": tor_peak}
            if last2 and last2.get("s") is not None and abs(last2["s"] - (r.get("s") or 0)) <= 1:
                s["psram_total"] = last2["psram_total"]
                s["internal_total"] = last2["internal_total"]
                s["core"] = last2["core"][0]
                s["core_peak"] = last2["core"][1]
            if lasttor:
                s["tor_c"] = lasttor["c_heap"][0]
            samples.append(s)
            p = per.setdefault(phase, {"rows": 0})
            p["rows"] += 1
            for k, f in (("tor_heap_max", max), ("psram_free_min", min), ("internal_free_min", min), ("psram_largest_min", min)):
                v = {"tor_heap_max": tor_now, "psram_free_min": ps_free, "internal_free_min": in_free, "psram_largest_min": ps_big}[k]
                p[k] = f(p[k], v) if k in p else v
    low = min(samples, key=lambda s: s["psram_free"]) if samples else None
    split = None
    if low and "psram_total" in low:
        used = low["psram_total"] - low["psram_free"]
        tor = low["tor_heap"] + low.get("tor_c", 0)
        split = {"phase": low["phase"], "s": low["s"], "psram_total_heap": low["psram_total"], "used": used,
                 "tor": tor, "tor_rust": low["tor_heap"], "tor_c": low.get("tor_c", 0), "core": low.get("core"),
                 "other": used - tor - (low.get("core") or 0), "largest_free_block": low["psram_largest"]}
    rest = [s for s in samples if s.get("tag") == "tick"][-3:]
    return {"run": Path(folder).name, "per_phase": per, "psram_low_point_split": split,
            "lowest_free": {"psram": min((s["psram_min"] for s in samples), default=None),
                            "internal": min((s["internal_min"] for s in samples), default=None)},
            "tor_heap_peak": max((s["tor_heap_peak"] for s in samples), default=None),
            "core_peak": max((s.get("core_peak") or 0 for s in samples), default=None),
            "at_rest_last_ticks": rest, "peak_top": peak_top,
            "stacks": stacks and {"s": stacks.get("s"), "tasks": stacks.get("tasks")}}


if __name__ == "__main__":
    print(json.dumps([run(f) for f in sys.argv[1:]], indent=1))
