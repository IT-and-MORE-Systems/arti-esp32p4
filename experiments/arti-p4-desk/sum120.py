"""#120 (LAB ONLY): one run's numbers per boot from a private capture: READY,
the region (its peak since the start, what was made in it and where), Tor's
heap outside the region (now and peak, from `mem_tor` rows), the C heap, the
thread stacks of the last `torstk` (sum of the Tor threads' stack sizes), the
streamed consensus load, every save row with the text place figures, the
update rows (kind, bytes, the highest stage peak), and, for a boot with a
requested update (`dir_update_asked`), the windows warm / update / rest.
Sizes, counts and times only; the capture stays private.

  python -B sum120.py PRIVATE/runs/RUN
"""
import json
import sys
from pathlib import Path


def rows(path):
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        i = line.find("{")
        if i < 0 or not line.startswith("SG"):
            continue
        try:
            yield line[:i].strip(), json.loads(line[i:])
        except ValueError:
            continue


def boots(rs):
    # A capture of a running board (no boot in it) counts as one boot.
    if not any(p == "SG27" and r.get("event") == "boot" for p, r in rs):
        return [list(rs)]
    out, cur = [], None
    for p, r in rs:
        if p == "SG27" and r.get("event") == "boot":
            cur = []
            out.append(cur)
        if cur is not None:
            cur.append((p, r))
    return out


def window(b, t0, t1):
    mt = [r for p, r in b if r.get("event") == "mem_tor" and isinstance(r.get("normal"), list) and t0 <= r.get("ms", 0) <= t1]
    ar = [r for p, r in b if p == "SG113" and r.get("event") == "arena" and t0 <= r.get("ms", 0) <= t1]
    mem = [r for p, r in b if r.get("event") == "mem" and isinstance(r.get("internal"), list) and t0 <= r.get("ms", 0) <= t1]
    w = {"from_ms": t0, "to_ms": t1 if t1 < 1 << 62 else None}
    if mt:
        w["outside_now_max"] = max(r["normal"][0] for r in mt)
        w["outside_now_min"] = min(r["normal"][0] for r in mt)
        w["outside_peak_since_start"] = max(r["normal"][1] for r in mt)
        w["c_heap_peak"] = max((r.get("c_heap") or [0, 0])[1] for r in mt)
    if ar:
        w["region_used_max"] = max(r["used"] for r in ar)
        w["region_used_last"] = ar[-1]["used"]
        w["region_peak_since_start"] = max(r["peak"] for r in ar)
        w["outside_lowest_free"] = min(r["psram_free_outside"] for r in ar)
        w["outside_lowest_largest"] = min(r["psram_largest_outside"] for r in ar)
    if mem:
        w["internal_lowest"] = min(r["internal"][1] if len(r["internal"]) > 1 else r["internal"][0] for r in mem)
    return w


def boot_summary(b):
    s = {}
    ready = [r["ms"] for p, r in b if p == "SG96" and r.get("event") == "phase" and r.get("phase") == "ready"]
    s["ready_ms"] = ready[0] if ready else None
    for p, r in b:
        e = r.get("event")
        if e == "tor_ready":
            s["tor_ready"] = {"warm": r.get("warm"), "since_start_ms": r.get("since_start_ms"),
                              "compact_load": r.get("compact_load"), "stream_load": r.get("stream_load")}
        elif e == "dir_loaded":
            s["dir_loaded"] = {k: r.get(k) for k in ("generation", "streamed", "decode_ms", "read_ms") if k in r} or {"keys": sorted(r)[:12]}
            ld = r.get("loaded") or {}
            if isinstance(ld, dict):
                s["dir_loaded"].update({k: ld.get(k) for k in ("generation", "streamed", "decode_ms", "read_ms")})
        elif e in ("dir_saved", "dir_compact_saved", "dir_save_waiting", "dir_save_deferred"):
            sv = r.get("saved") or {}
            s.setdefault("saves", []).append({
                "event": e, "ms": r.get("ms"), "place": r.get("place"), "waited_text_place": r.get("waited_text_place"),
                "psram_before": r.get("psram_before"), "save_heap": r.get("save_heap"),
                "written": sv.get("written"), "save_ms": sv.get("ms"),
                "compact_bytes": ((r.get("compact") or {}).get("saved") or {}).get("bytes")})
        elif e == "update":
            st = (r.get("detail") or {}).get("stages") or []
            s.setdefault("updates", []).append({"kind": r.get("kind"), "bytes": r.get("bytes"),
                                                "stage_peak_max": max((x.get("peak_before", 0) for x in st), default=None),
                                                "stages": [x.get("stage") for x in st]})
        elif e == "dir_update_asked":
            s["update_asked_ms"] = r.get("ms")
        elif p == "SG113" and e == "arena_block":
            s.setdefault("region_blocks", []).append({k: r.get(k) for k in ("size", "place", "task", "made_ms", "freed_ms", "step")})
    # The last `torstk` answer: its consecutive SG115 stack rows (several Tor
    # threads share a name, so every row counts).
    groups, cur, prev = [], [], None
    for i, (p, r) in enumerate(b):
        if p == "SG115" and r.get("event") == "stack":
            if prev is None or i != prev + 1:
                cur = []
                groups.append(cur)
            cur.append(r)
            prev = i
    if groups:
        s["tor_stacks_bytes"] = 1024 * sum(r["kib"] for r in groups[-1])
        s["tor_stacks_threads"] = len(groups[-1])
    s["whole"] = window(b, 0, 1 << 62)
    ua = s.get("update_asked_ms")
    if ua:
        saved_after = [x["ms"] for x in s.get("saves", []) if x["event"] == "dir_saved" and (x["ms"] or 0) > ua]
        end_u = (saved_after[0] + 5000) if saved_after else ua + 1080000
        s["warm_window"] = window(b, 0, ua)
        s["update_window"] = window(b, ua, end_u)
        s["rest_window"] = window(b, end_u + 60000, 1 << 62)
    return s


def main():
    folder = Path(sys.argv[1])
    out = {"run": folder.name, "boots": [boot_summary(b) for b in boots(list(rows(folder / "device.uart")))]}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
