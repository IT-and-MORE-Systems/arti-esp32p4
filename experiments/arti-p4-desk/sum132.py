"""#132 (LAB ONLY): as sum128.py, plus the #130/#131 region rows per boot: `SG130 region`
(desk) and `region` in the archive's `res` rows (`res.region`: heap figures, `rust_outside`,
`stacks`, `foreign`), `SG131 tor_stacks` (fewest bytes ever free per Tor thread),
`SG131 region_overhead`, `SG131 region_wipe` and `SG131 region_left`. Taken by pattern so a
row cut in the capture still counts. Sizes, counts, times and Tor's thread names only; the
capture stays private.

  python -B sum132.py PRIVATE/runs/RUN
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sum128  # noqa: E402

ARR = r'"%s":(\[[0-9,]+\])'


def fresh():
    return {"rows": 0, "peak_boot": 0, "largest_free_lowest": None, "refused": 0, "refused_size": 0,
            "below_reserve": 0, "escaped": 0, "escaped_bytes": 0, "escaped_live_peak": 0,
            "rust_outside_max": [0, 0, 0], "rust_outside_first": None, "rust_outside_last": None,
            "stacks_outside_max": 0, "other_stacks_inside_max": 0, "foreign_max": 0, "foreign_nonzero_rows": 0,
            "heap_meta_max": 0, "frag_permille_max": 0, "used_blocks_max": 0, "overhead_at_most_used": None,
            "cardfiles_peak": 0, "internal_lowest": None, "task_wdt": 0, "stacks": {}, "wipe": [], "left": [],
            "blocked": [], "phases": [], "events": {}}


def region(cur, heap, rust, stacks, foreign):
    cur["rows"] += 1
    if heap:
        cur["peak_boot"] = max(cur["peak_boot"], heap["peak_boot"])
        lf = heap["largest_free"]
        cur["largest_free_lowest"] = lf if cur["largest_free_lowest"] is None else min(cur["largest_free_lowest"], lf)
        for k in ("refused", "refused_size", "below_reserve", "escaped", "escaped_bytes", "escaped_live_peak"):
            cur[k] = max(cur[k], heap[k])
    if rust:
        cur["rust_outside_max"] = [max(a, b) for a, b in zip(cur["rust_outside_max"], rust)]
        cur["rust_outside_first"] = cur["rust_outside_first"] or rust
        cur["rust_outside_last"] = rust
    if stacks:
        cur["stacks_outside_max"] = max(cur["stacks_outside_max"], stacks[2])
        cur["other_stacks_inside_max"] = max(cur["other_stacks_inside_max"], stacks[4])
    if foreign is not None:
        cur["foreign_max"] = max(cur["foreign_max"], foreign)
        cur["foreign_nonzero_rows"] += foreign != 0


def rows131(path):
    out, cur = [], None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    any_boot = any(x.startswith("SG27") and '"event":"boot"' in x for x in lines)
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
        for m in re.finditer(ARR % "cardfiles", line):
            cur["cardfiles_peak"] = max(cur["cardfiles_peak"], json.loads(m.group(1))[1])
        for m in re.finditer(r'"internal":\[([0-9]+),([0-9]+)', line):
            v = int(m.group(2))
            if v >= 10000:
                cur["internal_lowest"] = v if cur["internal_lowest"] is None else min(cur["internal_lowest"], v)
        for m in re.finditer(r'"internal_lowest":([0-9]+)', line):
            v = int(m.group(1))
            cur["internal_lowest"] = v if cur["internal_lowest"] is None else min(cur["internal_lowest"], v)
        for ev in ("start_ceiling_exceeded", "tor_failed", "dir_save_error", "dir_save_waiting"):
            if f'"event":"{ev}"' in line:
                cur["events"][ev] = cur["events"].get(ev, 0) + 1
        if line.startswith("SG96") and '"event":"phase"' in line:
            m = re.search(r'"phase":"([a-z_]+)","ms":([0-9]+),"pct":([0-9]+),"blocked":([0-9]+)', line)
            if m:
                cur["phases"].append([m.group(1), int(m.group(2))])
                if int(m.group(4)):
                    cur["blocked"].append([int(m.group(4)), int(m.group(2))])
        row = None
        if line.startswith(("SG130 {", "SG131 {")):
            with contextlib.suppress(ValueError):
                row = json.loads(line[6:])
        if row and row["event"] == "region":
            heap = {k: row[k] for k in ("peak_boot", "largest_free", "refused", "refused_size", "below_reserve",
                                        "escaped", "escaped_bytes")}
            heap["escaped_live_peak"] = row["escaped_live"]
            region(cur, heap, None, row["stacks"], row["foreign"])
        elif row and row["event"] == "region_overhead":
            cur["heap_meta_max"] = max(cur["heap_meta_max"], row["heap_meta"])
            cur["frag_permille_max"] = max(cur["frag_permille_max"], row["frag_permille"])
            cur["used_blocks_max"] = max(cur["used_blocks_max"], row["used_blocks"])
            best = cur["overhead_at_most_used"]
            if best is None or row["used_blocks_bytes"] > best["used_blocks_bytes"]:
                cur["overhead_at_most_used"] = {k: row[k] for k in
                                                ("heap_meta", "used_blocks_bytes", "tor_block_bytes", "free",
                                                 "largest_free", "free_blocks", "frag_permille", "used_blocks")}
        elif row and row["event"] == "tor_stacks":
            for name, size, free, _inside in row["threads"]:
                key = f"{name} {size}"
                cur["stacks"][key] = min(cur["stacks"].get(key, free), free)
        elif row and row["event"] == "region_wipe":
            cur["wipe"].append(row)
        elif row and row["event"] == "region_left":
            cur["left"].append(row)
        for m in re.finditer(r'"region":\{"c_heap":\[[0-9,]+\],"foreign":(-?[0-9]+),"heap":(\[[0-9,]+\]),"on":true,'
                             r'"rust_outside":(\[[0-9,]+\]),"stacks":(\[[0-9,]+\])', line):
            h = json.loads(m.group(2))
            if len(h) == 20:
                heap = {"peak_boot": h[3], "largest_free": h[4], "refused": h[7], "refused_size": h[8],
                        "below_reserve": h[10], "escaped": h[11], "escaped_bytes": h[12], "escaped_live_peak": h[14]}
                region(cur, heap, json.loads(m.group(3)), json.loads(m.group(4)), int(m.group(1)))
    return out


def main():
    run = Path(sys.argv[1])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        sum128.main()
    out = json.loads(buf.getvalue())
    out["r131"] = rows131(run / "device.uart")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
