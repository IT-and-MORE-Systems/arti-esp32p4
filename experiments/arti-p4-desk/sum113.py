"""#113: one start of the desk board with Tor's arena (a PSRAM region handed
to Tor with simplego_tor_set_arena), summed from its private UART capture:
result, time to READY, the region's peak (the most in use at once), the normal
heap's peak (Tor's heap outside the region), the lowest largest free PSRAM
block outside the region (30 s samples), the largest single request, the
region in use at rest after READY, refusals, and the region blocks (size,
session step, task, made and freed ms) for identifying them.

  python -B sum113.py PRIVATE/runs/RUN [--since-ms MS] [more runs]

Built on sum112.summary (#112). Only counts, sizes, names of Tor's own tasks
and times leave the capture (no addresses, no keys).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cold109 as c109  # noqa: E402
import sum112  # noqa: E402

STEPS = ["boot", "hw_start", "preload_start", "preload_end", "session", "state_open", "dir_load_start",
         "dir_load_end", "client_built", "clock_accepted", "dir_joined", "bootstrap_start", "bootstrap_end", "tor_ready",
         "warmup_start", "warmup_end"]


def summary(folder, since_ms=0):
    out = sum112.summary(folder)
    rs = c109.rows(Path(folder) / "device.uart")
    starts = [i for i, (p, r) in enumerate(rs) if p == "SG27" and r.get("event") == "boot"]
    if starts:
        rs = rs[starts[-1]:]
    a_set = c109.last(rs, "arena_set")
    if a_set:
        out["arena_set"] = {k: a_set.get(k) for k in ("rc", "len", "largest_free", "psram_free_after", "min_bytes")}
    ar = [r for p, r in rs if p == "SG113" and r.get("event") == "arena" and r.get("ms", 0) >= since_ms]
    if ar:
        out["region_peak"] = max(r["peak"] for r in ar)
        out["region_refused"] = max(r["refused"] for r in ar)
        out["region_biggest_request"] = max(r["biggest"] for r in ar)
        out["region_lowest_largest_free"] = min(r["largest_free"] for r in ar)
        out["outside_lowest_largest_free"] = min(r["psram_largest_outside"] for r in ar)
        out["outside_lowest_free"] = min(r["psram_free_outside"] for r in ar)
        ready = [r for p, r in rs if p == "SG96" and r.get("event") == "phase" and r.get("phase") == "ready"]
        if ready:
            t = ready[0]["ms"]
            after = [r for r in ar if r["ms"] >= t + 60000 and r.get("tag") == "tick"]
            if after:
                out["region_used_at_rest"] = [after[0]["used"], after[-1]["used"]]
                out["region_blocks_at_rest"] = [after[0]["blocks"], after[-1]["blocks"]]
        stops = [r for r in ar if r.get("tag") in ("after_stop", "cancel_returned", "memory_back", "memory_not_back", "after_5s")]
        if stops:
            out["region_after_stop_or_cancel"] = [{"tag": r["tag"], "used": r["used"], "blocks": r["blocks"]} for r in stops]
    mt = [r for p, r in rs if r.get("event") == "mem_tor" and isinstance(r.get("normal"), list)]
    if mt:
        out["normal_heap_peak"] = max(r["normal"][1] for r in mt)
    blocks = [r for p, r in rs if p == "SG113" and r.get("event") == "arena_block"]
    if blocks:
        seen, keep = set(), []
        for b in blocks:
            key = (b["size"], b["made_ms"])
            if key in seen:
                continue
            seen.add(key)
            keep.append({"size": b["size"], "step": STEPS[b["step"]] if b["step"] < len(STEPS) else b["step"],
                         "task": b["task"], "made_s": round(b["made_ms"] / 1000, 1),
                         "freed_s": round(b["freed_ms"] / 1000, 1) if b["freed_ms"] else None,
                         "used_after": b["used_after"]})
        out["region_blocks"] = keep
    st = [r for p, r in rs if p == "SG113" and r.get("event") == "arena_starts"]
    if st:
        out["region_starts"] = [{"tag": r["tag"], "starts": r["starts"], "not_empty_at_start": r["not_empty_at_start"]} for r in st]
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    since = 0
    if "--since-ms" in args:
        i = args.index("--since-ms")
        since = int(args[i + 1])
        del args[i:i + 2]
    for f in args:
        print(json.dumps(summary(f, since)))
