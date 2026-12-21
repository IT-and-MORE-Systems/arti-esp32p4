"""#159 (LAB ONLY): as sum157.py, plus per boot (key "rows159"): dir_loaded region figures (used, blocks, largest free from the region row before it), region_wipe rows, tor_stop rows with steps, dl_trace encodings, STREAM_BODIES_TO_FILE mentions. Numbers only.
#157 (LAB ONLY): as sum155.py, plus the SG156 rows (tor_stopped: rc, ms, after_stop_return_ms, running/tasks/threads) and start_work_released refresh_waiting per boot (key "rows156").
#155 (LAB ONLY): as sum151.py, plus the rows tor_stop, arena_stop, start_work_released, dir_save_cancelled, dir_update_asked, dir_saved (ms/time) and the whole start_ceiling_exceeded row per boot (key "rows155").
#151 (LAB ONLY): as sum132.py, plus the #133 rows per boot: `SG133 region133` (`foreign`
read at one moment with `foreign_exact`, the requests of 256 KiB or more) and `SG133 eta`
(the estimate every 5 s, put next to the real time left until that start's READY row). The
older `foreign` of the SG130 rows stays as `foreign_max` / `foreign_nonzero_rows`. Sizes,
counts, times, phase names and Tor's thread names only; the capture stays private.

  python -B sum147.py PRIVATE/runs/RUN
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
            "blocked": [], "phases": [], "events": {}, "overflow": 0,
            "r133": {"rows": 0, "exact_rows": 0, "inexact_rows": 0, "foreign_exact_nonzero": [], "foreign_min": None,
                     "foreign_max": None, "tries_max": 0, "large_last": [], "large_refused": 0,
                     "archive_exact_rows": 0, "archive_inexact_rows": 0, "archive_exact_nonzero": []},
            "eta": [], "_eta": []}


def row133(cur, line):
    if '"event":"eta"' in line:
        m = re.search(r'"ms":([0-9]+),"phase":"([^"]+)","eta_s":([0-9]+),"v2_eta_s":([0-9]+),"basis":([0-9]+),'
                      r'"v2_basis":([0-9]+),"uncertain":([0-9]+),"permille":([0-9]+)', line)
        if m:
            cur["_eta"].append([int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4)),
                                int(m.group(7)), int(m.group(8))])
    elif '"event":"region133"' in line:
        m = re.search(r'"foreign":(-?[0-9]+),"foreign_exact":([0-9]+),"foreign_tries":([0-9]+)', line)
        t = cur["r133"]
        if m:
            f, exact, tries = map(int, m.groups())
            t["rows"] += 1
            t["exact_rows" if exact == 1 else "inexact_rows"] += 1
            if exact == 1 and f:
                t["foreign_exact_nonzero"].append(f)
            t["foreign_min"] = f if t["foreign_min"] is None else min(t["foreign_min"], f)
            t["foreign_max"] = f if t["foreign_max"] is None else max(t["foreign_max"], f)
            t["tries_max"] = max(t["tries_max"], tries)
        m = re.search(r'"large_last":(\[[0-9,]+\])', line)
        if m:
            for v in json.loads(m.group(1)):
                if v and v not in t["large_last"]:
                    t["large_last"].append(v)
        m = re.search(r'"large_refused":([0-9]+)', line)
        if m:
            t["large_refused"] = max(t["large_refused"], int(m.group(1)))


def close_eta(cur, ready_ms):
    rows = cur["_eta"]
    cur["_eta"] = []
    if not rows:
        return
    still, run = 0, 0
    for a, b in zip(rows, rows[1:]):
        run = run + 1 if a[2] == b[2] else 0
        still = max(still, run)
    cur["eta"].append({"ready_ms": ready_ms, "longest_unchanged_steps": still,
                       "rows": [{"ms": r[0], "phase": r[1], "eta_s": r[2], "v2_eta_s": r[3], "uncertain": r[4],
                                 "permille": r[5],
                                 "left_s": round((ready_ms - r[0]) / 1000) if ready_ms else None} for r in rows]})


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
        cur["overflow"] += "stack overflow" in line or "Stack protection fault" in line
        if line.startswith("SG133 {"):
            row133(cur, line)
        for m in re.finditer(ARR % "cardfiles", line):
            cur["cardfiles_peak"] = max(cur["cardfiles_peak"], json.loads(m.group(1))[1])
        for m in re.finditer(r'"internal":\[([0-9]+),([0-9]+)', line):
            v = int(m.group(2))
            if v >= 10000:
                cur["internal_lowest"] = v if cur["internal_lowest"] is None else min(cur["internal_lowest"], v)
        for m in re.finditer(r'"internal_lowest":([0-9]+)', line):
            v = int(m.group(1))
            cur["internal_lowest"] = v if cur["internal_lowest"] is None else min(cur["internal_lowest"], v)
        for ev in ("start_ceiling_exceeded", "tor_failed", "dir_save_error", "dir_save_waiting", "dir_save_deferred"):
            if f'"event":"{ev}"' in line:
                cur["events"][ev] = cur["events"].get(ev, 0) + 1
        if line.startswith("SG96") and '"event":"phase"' in line:
            m = re.search(r'"phase":"([a-z_]+)","ms":([0-9]+),"pct":([0-9]+),"blocked":([0-9]+)', line)
            if m:
                cur["phases"].append([m.group(1), int(m.group(2))])
                if m.group(1) == "ready":
                    close_eta(cur, int(m.group(2)))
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
        for m in re.finditer(r'"foreign_exact":\[(-?[0-9]+),([01]),[0-9]+,[0-9]+\]', line):
            t = cur["r133"]
            t["archive_exact_rows" if m.group(2) == "1" else "archive_inexact_rows"] += 1
            if m.group(2) == "1" and int(m.group(1)):
                t["archive_exact_nonzero"].append(int(m.group(1)))
        for m in re.finditer(r'"region":\{"c_heap":\[[0-9,]+\],(?:"dma":(\[[-0-9,]+\]),)?"foreign":(-?[0-9]+),(?:"foreign_exact":\[[-0-9,]+\],)?'
                             r'"heap":(\[[0-9,]+\]),(?:"large":(\[[-0-9,]+\]),)?"on":true,(?:"refusal":(\[[-0-9,]+\]),)?'
                             r'"rust_outside":(\[[0-9,]+\]),"stacks":(\[[0-9,]+\])(?:,"sync":(\[[-0-9,]+\]))?', line):
            h = json.loads(m.group(3))
            if m.group(8) is not None:
                cur.setdefault("sync", []).append(json.loads(m.group(8)))
                cur.setdefault("refusal", []).append(json.loads(m.group(5)))
                cur.setdefault("dma", []).append(json.loads(m.group(1)))
                cur.setdefault("heap_rows", []).append(h)
                lg = json.loads(m.group(4)) if m.group(4) else []
                cur["large_max"] = max([cur.get("large_max", 0)] + [v for v in lg if v > 0])
            mt = re.search(r'"tls":(\[[-0-9,]+\])', line[m.start():])
            if mt:
                cur.setdefault("tls", []).append(json.loads(mt.group(1)))
            if len(h) == 20:
                cur.setdefault("rust_blocks", []).append([h[1], h[5], h[18]])
                heap = {"peak_boot": h[3], "largest_free": h[4], "refused": h[7], "refused_size": h[8],
                        "below_reserve": h[10], "escaped": h[11], "escaped_bytes": h[12], "escaped_live_peak": h[14]}
                region(cur, heap, json.loads(m.group(6)), json.loads(m.group(7)), int(m.group(2)))
    for cur in out:
        close_eta(cur, None)
        del cur["_eta"]
        foreign_verdict(cur["r133"])
    return out


def rows141(path):
    """#143: the SG141 rows (tag_site, zones, left_new, left_group), kept whole per boot
    (addresses are code addresses of the image; resolved by tags141.py against the ELF)."""
    out, cur = [], None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("SG27") and '"event":"boot"' in line:
            cur = {"tag_site": [], "zones": [], "left_new": [], "left_group": []}
            out.append(cur)
        if cur is None and line.startswith("SG141 {"):
            cur = {"tag_site": [], "zones": [], "left_new": [], "left_group": []}
            out.append(cur)
        if cur is not None and line.startswith("SG141 {"):
            with contextlib.suppress(ValueError):
                row = json.loads(line[6:])
                if row.get("event") in cur:
                    cur[row["event"]].append(row)
    return out


KEEP155 = ("tor_stop", "arena_stop", "start_work_released", "dir_save_cancelled", "dir_update_asked", "dir_saved",
           "start_ceiling_exceeded", "arena_restart", "dir_save_deferred", "dir_save_waiting")


def rows155(path):
    """#155: per boot, the stop / hold / save / ceiling rows whole (sizes, times and counts only)."""
    out, cur = [], None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("SG27") and '"event":"boot"' in line:
            cur = {k: [] for k in KEEP155}
            out.append(cur)
        if cur is None:
            cur = {k: [] for k in KEEP155}
            out.append(cur)
        m = re.match(r"SG[0-9]+ (\{.*\})\s*$", line)
        if m and any(f'"event":"{k}"' in line for k in KEEP155):
            with contextlib.suppress(ValueError):
                row = json.loads(m.group(1))
                if row.get("event") in cur:
                    cur[row["event"]].append(row)
    return out


def foreign_verdict(t):
    """#135: the `foreign` row's verdict: 0 in every exact row (the desk's and the
    archive's), inexact rows counted, not judged. The region cannot receive a
    foreign allocation by construction (#131: its heap has only PID7; host test
    test_region_131.c `test_foreign`, 0 of 546 foreign requests in the region);
    the reading only shows it while no Tor allocation is in flight."""
    exact = t["exact_rows"] + t["archive_exact_rows"]
    nonzero = len(t["foreign_exact_nonzero"]) + len(t["archive_exact_nonzero"])
    t["foreign_verdict"] = "FAIL" if nonzero else ("PASS" if exact else "NO EXACT ROW")
    t["foreign_counted"] = {"exact": exact, "exact_nonzero": nonzero,
                            "inexact": t["inexact_rows"] + t["archive_inexact_rows"]}


def rows156(path):
    """#157: per boot, the SG156 tor_stopped rows (numbers only)."""
    out, cur = [], None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("SG27") and '"event":"boot"' in line:
            cur = []
            out.append(cur)
        m = re.match(r"SG156 (\{.*\})\s*$", line)
        if m:
            if cur is None:
                cur = []
                out.append(cur)
            with contextlib.suppress(ValueError):
                cur.append(json.loads(m.group(1)))
    return out


def rows159(path):
    """#159: per boot, region used/blocks/largest free before dir_consensus (the dir_loaded row), every wipe, the stop rows
    with their steps, the consensus encodings (numbers and names only)."""
    out, cur, last_lf = [], None, None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("SG27") and '"event":"boot"' in line:
            cur = {"loaded": [], "wipe": [], "stop": [], "stopped": [], "dl": [], "stream_bodies_mentions": 0}
            out.append(cur)
        if cur is None:
            cur = {"loaded": [], "wipe": [], "stop": [], "stopped": [], "dl": [], "stream_bodies_mentions": 0}
            out.append(cur)
        cur["stream_bodies_mentions"] += "STREAM_BODIES_TO_FILE" in line
        m = re.search(r'"region":\{"c_heap":\[[0-9,]+\],(?:"dma":\[[-0-9,]+\],)?"foreign":-?[0-9]+,(?:"foreign_exact":\[[-0-9,]+\],)?"heap":(\[[0-9,]+\])', line)
        if m:
            try:
                h = json.loads(m.group(1))
            except ValueError:
                h = []
            if len(h) == 20:
                last_lf = [h[0], h[1], h[4]]
        mm = re.match(r"SG[0-9]+ (\{.*\})\s*$", line)
        if not mm:
            continue
        with contextlib.suppress(ValueError):
            row = json.loads(mm.group(1))
            ev = row.get("event")
            if ev == "dir_loaded":
                res = row.get("res", {})
                ld = row.get("loaded") or {}
                cur["loaded"].append({"ms": row.get("ms"), "heap": res.get("heap"), "blocks": res.get("blocks"),
                                      "heap_peak": res.get("heap_peak"), "generation": ld.get("generation"),
                                      "slot": ld.get("slot"), "rejected": ld.get("rejected"),
                                      "compact": (ld.get("compact") or {}).get("reason"), "region_row_before": last_lf})
            elif ev == "region_wipe":
                cur["wipe"].append({k: row.get(k) for k in ("tag", "rc", "took_ms", "free_blocks", "left_blocks", "left_bytes", "not_wiped", "intact")})
            elif ev in ("tor_stop", "tor_stopped"):
                cur["stop" if ev == "tor_stop" else "stopped"].append(row)
            elif ev == "dl_trace":
                cur["dl"].append({k: row.get(k) for k in ("encoding", "total", "ms", "in", "out") if k in row})
    return out


def main():
    run = Path(sys.argv[1])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        sum128.main()
    out = json.loads(buf.getvalue())
    out["r131"] = rows131(run / "device.uart")
    out["r141"] = rows141(run / "device.uart")
    out["rows155"] = rows155(run / "device.uart")
    out["rows156"] = rows156(run / "device.uart")
    out["rows159"] = rows159(run / "device.uart")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
