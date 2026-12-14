"""#112: one start of the desk board on the Phone's fragmented PSRAM, summed
from its private UART capture: result, the refused block (size, largest free
block, session step), Tor heap peak, lowest largest free PSRAM block, the
largest single request, times, the yield row, and any abort or panic line.

  python -B sum112.py PRIVATE/runs/RUN [more runs]   one JSON line per run

Built on cold109.summary (#109). Only counts, sizes and times leave the
capture (no addresses, no keys).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cold109 as c109  # noqa: E402


def summary(folder):
    out = c109.summary(folder)
    text = Path(folder, "device.uart").read_text(encoding="utf-8", errors="replace")
    rs = c109.rows(Path(folder) / "device.uart")
    starts = [i for i, (p, r) in enumerate(rs) if p == "SG27" and r.get("event") == "boot"]
    if starts:
        rs = rs[starts[-1]:]
    ph = c109.last(rs, "phone_heap")
    if ph:
        out["phone_heap"] = {k: ph.get(k) for k in ("target", "hole", "freed", "psram_free_after", "largest_after")}
    pk = c109.last(rs, "phone")
    if pk:
        out["ceiling_kb"] = pk.get("kb")
    ce = c109.last(rs, "start_ceiling_exceeded")
    if ce:
        out["stopped"] = {k: ce.get(k) for k in ("at", "ceiling", "heap_seen", "heap_now", "refused", "refused_size",
                                                 "refused_largest_free", "refused_step", "biggest_request")}
    mem = [r for p, r in rs if p == "SG92" and r.get("event") == "mem" and isinstance(r.get("psram"), list)]
    if mem:
        low = min(mem, key=lambda r: r["psram"][2])
        out["lowest_largest_free_psram"] = low["psram"][2]
        out["lowest_largest_free_psram_at_s"] = low.get("s")
        out["psram_free_at_that_sample"] = low["psram"][0]
        out["mem_samples"] = len(mem)
    mt = [r for p, r in rs if r.get("event") == "mem_tor"]
    if mt:
        out["heap_peak_mem_tor"] = max((r.get("heap") or [0, 0])[1] for r in mt)
        tops = [b[0] for r in mt for b in (r.get("peak_top") or [])]
        out["largest_live_block_seen"] = max(tops) if tops else None
    y = c109.last(rs, "yield")
    if y:
        out["yield"] = {k: y.get(k) for k in ("idle_gap_ms", "idle_gap_boot_ms", "tor_longest_stretch_ms", "tor_yields")}
    out["abort_lines"] = [l.strip()[:120] for l in text.splitlines()
                          if "memory allocation of" in l or "failed printing" in l or "abort() was called" in l][:5]
    out["wdt_lines"] = sum(1 for l in text.splitlines() if "task_wdt" in l)
    return out


if __name__ == "__main__":
    for f in sys.argv[1:]:
        print(json.dumps(summary(f)))
