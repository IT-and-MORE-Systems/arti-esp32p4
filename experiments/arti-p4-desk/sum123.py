"""#123 (LAB ONLY): one run's numbers per boot from a private capture, as
sum122.py, plus the #123 figures: the microdescriptor card counters
(`bootstrap` rows' `mdcard`: texts and bytes written, card writes and their
time, texts read back, card reads and their time, texts refused, files made,
texts kept in RAM), the idle gate (`gate`: ticks slept, yield points that
found an idle task starved), Tor's heap peak per bootstrap phase with the
phase's first and last time, and the task watchdog reports per boot (with the
tasks named running). Sizes, counts and times only; the capture stays private.

  python -B sum123.py PRIVATE/runs/RUN
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sum120  # noqa: E402
import sum122  # noqa: E402,F401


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
        out["boots"].append(s)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
