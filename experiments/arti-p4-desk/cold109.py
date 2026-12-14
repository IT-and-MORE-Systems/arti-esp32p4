"""#109: one cold (or warm) start of the desk board, summed from its private
UART capture: result, times, Tor heap peak and the peak per phase, the three
largest blocks at the peak, the packed texts, the first save.

  python -B cold109.py PRIVATE/runs/RUN [more runs]   one JSON line per run

Phases (directory stage log of the start, tor-dirmgr `lab::stage`):
  consensus fetch and decompress   request .. expanded
  consensus parse and verify       expanded .. verified (parse, store,
                                   certificates, signature check)
  microdescriptors                 verified .. the last stage before ready
                                   (fetch, parse and store overlap: #099
                                   applies each response as it arrives)
  first circuits                   that stage .. Tor ready
Only counts, sizes and times leave the capture (no addresses, no keys).
"""
import json
import re
import sys
from pathlib import Path

ROW = re.compile(r"(SG\d+) (\{.*\})\s*$")


def rows(path):
    out = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = ROW.search(line)
        if not m:
            continue
        try:
            out.append((m.group(1), json.loads(m.group(2))))
        except ValueError:
            pass
    return out


def last(rs, event, prefix=None):
    hit = [r for p, r in rs if r.get("event") == event and (prefix is None or p == prefix)]
    return hit[-1] if hit else None


def summary(folder):
    rs = rows(Path(folder) / "device.uart")
    # Only the last boot: the first lines of a capture can be the previous
    # boot's, buffered when the port opened (t109c5's first mem_tor row).
    starts = [i for i, (p, r) in enumerate(rs) if p == "SG27" and r.get("event") == "boot"]
    if starts:
        rs = rs[starts[-1]:]
    phases = [(r.get("phase"), r.get("ms")) for p, r in rs if p == "SG96" and r.get("event") == "phase"]
    first = {}
    for name, ms in phases:
        first.setdefault(name, ms)
    out = {"run": Path(folder).name}
    fit = last(rs, "fit")
    if fit:
        out["fit_kb"], out["margin_kb"], out["cold"] = fit.get("kb"), fit.get("margin_kb"), fit.get("cold")
    pk = last(rs, "pack", "SG109")
    out["pack_level"] = pk.get("level") if pk else None
    blocked = [r for p, r in rs if p == "SG96" and r.get("event") == "phase" and r.get("phase") == "blocked"]
    out["result"] = "BLOCKED" if blocked else ("READY" if "ready" in first else "no end seen")
    if blocked:
        out["blocked_reason"] = blocked[0].get("blocked")
    ce = last(rs, "start_ceiling_exceeded")
    if ce:
        out["ceiling_exceeded"] = {k: ce.get(k) for k in ("at", "ceiling", "heap_seen", "heap_now")}
    for k in ("dir_consensus", "dir_certs", "dir_microdescs", "first_circuit", "ready", "blocked"):
        if k in first:
            out[f"t_{k}_s"] = round(first[k] / 1000, 1)
    tr = last(rs, "tor_ready")
    if tr:
        out["tor_ready_since_start_ms"] = tr.get("since_start_ms")
        out["bootstrap_ms"] = tr.get("bootstrap_ms")
    sp = last(rs, "start_peak")
    out["start_peak"] = sp.get("heap_peak") if sp else None
    boots = [r for p, r in rs if r.get("event") == "bootstrap"]
    if boots:
        out["heap_peak_bootstrap_rows"] = max(b["res"].get("heap_peak", 0) for b in boots)
        packs = [b["res"].get("pack") for b in boots if b["res"].get("pack")]
        if packs:
            out["pack_waiting_peak"] = max(p[5] for p in packs)
    st = last(rs, "start_stages")
    if st:
        stages = st.get("stages") or []
        out["stages"] = [[s["stage"], s["heap"], s["peak_before"], s["ms"]] for s in stages]
        names = [s["stage"] for s in stages]

        def peak(a, b):
            ia = names.index(a) if a in names else None
            ib = names.index(b) if b in names else None
            if ia is None or ib is None or ib <= ia:
                return None
            return max(s["peak_before"] for s in stages[ia + 1:ib + 1])
        tail = names[-1] if names else None
        out["phase_peaks"] = {
            "consensus_fetch_decompress": peak("request", "expanded"),
            "consensus_parse_verify": peak("expanded", "verified"),
            "microdescriptors": peak("verified", tail) if tail and tail != "verified" else None,
            "first_circuits": st.get("peak_since_last"),
        }
        out["last_stage"] = tail
        out["pack"] = dict(zip(["raw_in", "z_out", "jobs", "work_ms", "waiting", "waiting_peak", "left_raw", "threads"],
                               st.get("pack") or []))
    mt = [r for p, r in rs if r.get("event") == "mem_tor"]
    if mt:
        m = max(mt, key=lambda r: r.get("peak_top_level", 0))
        out["peak_top3"] = [b[0] for b in (m.get("peak_top") or [])[:3]]
        out["peak_top_level"] = m.get("peak_top_level")
    ds = last(rs, "dir_saved")
    if ds:
        sv = ds.get("saved") or {}
        out["first_save"] = {"heap": ds.get("save_heap"), "ms": sv.get("ms"), "readback_ms": sv.get("readback_ms"),
                             "written": sv.get("written"), "freed": sv.get("freed_bytes"), "packed": sv.get("packed_bytes")}
    out["panic"] = any("Guru Meditation" in l or "panicked" in l
                       for l in Path(folder, "device.uart").read_text(encoding="utf-8", errors="replace").splitlines())
    out["boots_in_capture"] = len(starts)
    return out


if __name__ == "__main__":
    for f in sys.argv[1:]:
        print(json.dumps(summary(f)))
