"""#124 (LAB ONLY): as sum123.py, plus per save (`dir_saved`) the region's
place (peak bytes in use, span), Tor's heap outside the region during the save
(`place.normal_peak`: the place's blocks are not in it; `save_heap.peak` counts
them, which #123's save totals added twice), the wait for missing
microdescriptors (`md_wait`), the directory's policy table (all, distinct
values written) and Tor's total (place peak + normal peak + C heap + the
stacks, 1,253,376 B), and per update its stages and peak. As sum123.py: the
#123 figures: the microdescriptor card counters
(`bootstrap` rows' `mdcard`: texts and bytes written, card writes and their
time, texts read back, card reads and their time, texts refused, files made,
texts kept in RAM), the idle gate (`gate`: ticks slept, yield points that
found an idle task starved), Tor's heap peak per bootstrap phase with the
phase's first and last time, and the task watchdog reports per boot (with the
tasks named running). Sizes, counts and times only; the capture stays private.

  python -B sum124.py PRIVATE/runs/RUN
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sum120  # noqa: E402
import sum122  # noqa: E402,F401

STACKS = 1_253_376


def wdt_per_boot(path):
    out, cur = [], None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    any_boot = any(x.startswith("SG27") and '"event":"boot"' in x for x in lines)
    for i, line in enumerate(lines):
        if line.startswith("SG27") and '"event":"boot"' in line:
            cur = {"reports": 0, "running": []}
            out.append(cur)
        if cur is None:
            if any_boot:
                continue
            cur = {"reports": 0, "running": []}
            out.append(cur)
        if "task_wdt: Task watchdog got triggered" in line:
            cur["reports"] += 1
            m = re.search(r"\((\d+)\)", line)
            run = [re.sub(r"^.*task_wdt: ", "", x).strip() for x in lines[i + 3:i + 5]]
            cur["running"].append({"ms": int(m.group(1)) if m else None, "cpu": run})
    return out


def main():
    run = Path(sys.argv[1])
    rs = list(sum120.rows(run / "device.uart"))
    wd = wdt_per_boot(run / "device.uart")
    out = {"run": run.name, "boots": []}
    for k, b in enumerate(sum120.boots(rs)):
        s = sum120.boot_summary(b)
        s.pop("dir_loaded", None)
        s["card"] = [r.get("detail", {}).get("card") for p, r in b if r.get("event") == "update"]
        st = [r for p, r in b if r.get("event") == "start_stages"]
        s["start_stages"] = [{"stage": x.get("stage"), "ms": x.get("ms"), "peak_before": x.get("peak_before")}
                             for x in (st[-1].get("stages", []) if st else [])]
        bs = [r for p, r in b if r.get("event") == "bootstrap" and isinstance(r.get("res"), dict)]
        phases = {}
        for r in bs:
            ph = phases.setdefault(r.get("phase"), {"first_ms": r.get("ms"), "last_ms": r.get("ms"), "heap_max": 0, "phase_peak_max": 0})
            ph["last_ms"] = r.get("ms")
            ph["heap_max"] = max(ph["heap_max"], r["res"].get("heap") or 0)
            ph["phase_peak_max"] = max(ph["phase_peak_max"], r["res"].get("phase_peak") or 0)
        s["phases"] = phases
        s["heap_peak_bootstrap"] = max((r["res"].get("heap_peak") or 0 for r in bs), default=None)
        s["mdcard_last"] = bs[-1]["res"].get("mdcard") if bs else None
        s["gate_last"] = bs[-1]["res"].get("gate") if bs else None
        s["pack_last"] = bs[-1]["res"].get("pack") if bs else None
        s["wdt_last"] = bs[-1]["res"].get("wdt") if bs else None
        ts = [r.get("ms") for p, r in b if r.get("event") == "tor_start"]
        s["tor_start_ms"] = ts[-1] if ts else None
        ck = [r.get("save_checks") for p, r in b if r.get("event") == "mem_tor" and r.get("save_checks")]
        s["save_checks_last"] = ck[-1] if ck else None
        s["panic"] = any("Guru Meditation" in json.dumps(r) for p, r in b)
        s["task_wdt"] = wd[k] if k < len(wd) else None
        s["saves"] = []
        for p, r in b:
            if r.get("event") != "dir_saved":
                continue
            pl = r.get("place") or {}
            c_heap = (r.get("res") or {}).get("c_heap")
            sv = {"ms": (r.get("res") or {}).get("t_ms"), "place_peak": pl.get("peak"), "span": pl.get("span"),
                  "normal_before": pl.get("normal_before"), "normal_peak": pl.get("normal_peak"),
                  "save_heap": r.get("save_heap"), "md_wait": r.get("md_wait"), "checks": r.get("checks"),
                  "tables": (r.get("compact") or {}).get("tables"), "rows": ((r.get("compact") or {}).get("saved") or {}).get("rows"),
                  "save_ms": (r.get("saved") or {}).get("ms"), "microdescs": ((r.get("saved") or {}).get("summary") or {}).get("microdescs"),
                  "internal": (r.get("res") or {}).get("internal"), "wdt": (r.get("res") or {}).get("wdt")}
            sv["tor_total_wo_c"] = (pl.get("peak") or 0) + (pl.get("normal_peak") or 0) + STACKS
            s["saves"].append(sv)
        s["updates"] = [{"dur_ms": r.get("dur_ms"), "kind": r.get("kind"), "bytes": r.get("bytes"),
                         "stages": (r.get("detail") or {}).get("stages"), "heap_peak": (r.get("res") or {}).get("heap_peak"),
                         "c_peak": max([d.get("c_peak") or 0 for d in (r.get("detail") or {}).get("decodes", [])] or [0]),
                         "internal": (r.get("res") or {}).get("internal")}
                        for p, r in b if r.get("event") == "update"]
        mt = [r for p, r in b if r.get("event") == "mem_tor"]
        s["mem_tor_last"] = {k2: mt[-1].get(k2) for k2 in ("heap", "normal", "c_heap", "blocks", "peak_top", "save_checks")} if mt else None
        out["boots"].append(s)
    out["saves_raw"] = saves_raw(run / "device.uart")
    print(json.dumps(out, indent=1))


def saves_raw(path):
    """#124: every `dir_saved` row by pattern, per boot (a row cut by another
    task's print in the capture is not parsed as JSON by sum120.rows)."""
    out, boot = [], -1
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("SG27") and '"event":"boot"' in line:
            boot += 1
        if '"event":"dir_saved"' not in line:
            continue
        g = lambda pat: (lambda m: json.loads(m.group(1)) if m else None)(re.search(pat, line))
        place = g(r'"place":(\{[^}]*\})') or {}
        sv = {"boot": max(boot, 0), "place": place, "md_wait": g(r'"md_wait":(\[[0-9,]*\])'),
              "tables": g(r'"tables":(\[[0-9,]*\])'), "rows": g(r'"rows":([0-9]+),"slot"'),
              "save_heap": g(r'"save_heap":(\{[^}]*\})'), "internal": g(r'"internal":(\[[0-9,]*\])'),
              "c_heap": g(r'"c_heap":(\[[0-9,]*\])'), "wdt": g(r'"wdt":([0-9]+)'), "cut": line.count(" {\"") > 1}
        sv["place_plus_normal_plus_stacks"] = (place.get("peak") or 0) + (place.get("normal_peak") or 0) + STACKS
        out.append(sv)
    return out


if __name__ == "__main__":
    main()
