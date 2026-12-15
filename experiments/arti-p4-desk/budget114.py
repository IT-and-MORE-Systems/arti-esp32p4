"""#114: the figures of the Phone's total budget from desk runs (private UART
captures): Tor's normal heap (its Rust heap outside the region; `mem_tor`
rows) at its peak and at rest, the archive's C heap peak, the region's peak,
and the lowest free PSRAM outside the region (30 s samples), between two
times of the capture (ms since boot; default: the whole last boot).

  python -B budget114.py PRIVATE/runs/RUN [FROM_MS [TO_MS]]

Only sizes and times leave the capture.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cold109 as c109  # noqa: E402


def figures(folder, t0=0, t1=1 << 62):
    rs = c109.rows(Path(folder) / "device.uart")
    starts = [i for i, (p, r) in enumerate(rs) if p == "SG27" and r.get("event") == "boot"]
    if starts:
        rs = rs[starts[-1]:]
    inside = [(p, r) for p, r in rs if t0 <= r.get("ms", 0) <= t1]
    mt = [r for p, r in inside if r.get("event") == "mem_tor" and isinstance(r.get("normal"), list)]
    ar = [r for p, r in inside if p == "SG113" and r.get("event") == "arena"]
    ready = [r["ms"] for p, r in rs if p == "SG96" and r.get("event") == "phase" and r.get("phase") == "ready"]
    out = {"from_ms": t0, "to_ms": t1 if t1 < 1 << 62 else None, "ready_ms": ready[0] if ready else None}
    if mt:
        out["normal_now_max"] = max(r["normal"][0] for r in mt)
        out["normal_peak"] = max(r["normal"][1] for r in mt)
        out["c_heap_peak"] = max((r.get("c_heap") or [0, 0])[1] for r in mt)
        if ready:
            rest = [r for r in mt if r["ms"] >= ready[0] + 60000]
            if rest:
                out["normal_at_rest"] = [min(r["normal"][0] for r in rest), max(r["normal"][0] for r in rest)]
    if ar:
        out["region_peak"] = max(r["peak"] for r in ar)
        out["region_used_last"] = ar[-1]["used"]
        out["outside_lowest_free"] = min(r["psram_free_outside"] for r in ar)
        out["outside_lowest_largest"] = min(r["psram_largest_outside"] for r in ar)
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    t0 = int(a[1]) if len(a) > 1 else 0
    t1 = int(a[2]) if len(a) > 2 else 1 << 62
    print(json.dumps(figures(a[0], t0, t1)))
