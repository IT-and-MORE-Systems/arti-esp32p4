"""#126 (LAB ONLY): as sum124.py, plus the #125 counters per boot: `res.mdspool`
(the highest value of each counter over the boot's rows; [5] = most bodies
decoded at once) and `cardfiles` from `res` and `dir_saved` ([1] = peak, [3] =
waits that ran out), taken by pattern so a row cut in the capture still counts,
and Tor's totals: the start (region in use 0, heap outside at its peak before
the first save ended, C heap peak, stacks) and each save (place peak + heap
outside at its peak + C heap peak + stacks). Sizes, counts and times only; the
capture stays private.

  python -B sum126.py PRIVATE/runs/RUN
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sum124  # noqa: E402


def counters(path):
    out, cur = [], None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    any_boot = any(x.startswith("SG27") and '"event":"boot"' in x for x in lines)

    def fresh():
        return {"mdspool_max": None, "cardfiles_max": None, "dir_saved": [], "rows_mdspool": 0, "rows_cardfiles": 0,
                "c_heap_peak": 0, "outside_peak": 0, "internal_lowest": None, "task_wdt": 0}

    def merge(old, new):
        return new if old is None else [max(a, b) for a, b in zip(old, new)]

    for line in lines:
        if line.startswith("SG27") and '"event":"boot"' in line:
            cur = fresh()
            out.append(cur)
        if cur is None:
            if any_boot:
                continue
            cur = fresh()
            out.append(cur)
        cur["task_wdt"] += "task_wdt: Task watchdog got triggered" in line
        for key in ("mdspool", "cardfiles"):
            for m in re.finditer(rf'"{key}":(\[[0-9,]+\])', line):
                cur[f"rows_{key}"] += 1
                cur[f"{key}_max"] = merge(cur[f"{key}_max"], json.loads(m.group(1)))
        for m in re.finditer(r'"c_heap":\[([0-9]+),([0-9]+)', line):
            cur["c_heap_peak"] = max(cur["c_heap_peak"], int(m.group(2)))
        if '"event":"mem_tor"' in line:
            m = re.search(r'"normal":\[([0-9]+),([0-9]+)', line)
            if m:
                cur["outside_peak"] = max(cur["outside_peak"], int(m.group(2)))
        for m in re.finditer(r'"internal":\[([0-9]+),([0-9]+)', line):
            v = int(m.group(2))
            if v < 10000:  # not the heap row (bytes)
                continue
            cur["internal_lowest"] = v if cur["internal_lowest"] is None else min(cur["internal_lowest"], v)
        if '"event":"dir_saved"' in line:
            def g(pat):
                m = re.search(pat, line)
                return json.loads(m.group(1)) if m else None
            place = g(r'"place":(\{[^}]*\})') or {}
            sv = {"place": place, "md_wait": g(r'"md_wait":(\[[0-9,]*\])'), "cardfiles": g(r'"cardfiles":(\[[0-9,]*\])'),
                  "tables": g(r'"tables":(\[[0-9,]*\])'), "save_heap": g(r'"save_heap":(\{[^}]*\})'),
                  "t_ms": g(r'"t_ms":([0-9]+)'), "outside_peak_so_far": cur["outside_peak"]}
            if place.get("peak"):
                sv["place_plus_outside_plus_stacks"] = place["peak"] + (place.get("normal_peak") or 0) + sum124.STACKS
            cur["dir_saved"].append(sv)
    return out


def main():
    run = Path(sys.argv[1])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        sum124.main()
    out = json.loads(buf.getvalue())
    out.pop("saves_raw", None)
    out["r125"] = counters(run / "device.uart")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
