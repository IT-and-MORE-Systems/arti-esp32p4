"""#114: one start of the desk board with Tor's region in its fixed layout,
summed from its private UART capture: sum113's figures plus the layout (text
place, list places, the largest text, the most in the list places at once,
refusals because a place was taken), the directory loaded at the start
(generation, its newest consensus), the directory updates (diff or full),
and every save (time, PSRAM free and largest block outside the region before
it, the rule's need, Tor's heap before the snapshot, before, at the peak and
after the save: the save's own need is peak minus pre-snapshot).

  python -B sum114.py PRIVATE/runs/RUN [--since-ms MS] [more runs]

Only counts, sizes, names of Tor's own tasks and times leave the capture.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cold109 as c109  # noqa: E402
import sum113  # noqa: E402

PLACES = ["text", "list", "list"]


def summary(folder, since_ms=0):
    out = sum113.summary(folder, since_ms)
    rs = c109.rows(Path(folder) / "device.uart")
    starts = [i for i, (p, r) in enumerate(rs) if p == "SG27" and r.get("event") == "boot"]
    if starts:
        rs = rs[starts[-1]:]
    ar = [r for p, r in rs if p == "SG113" and r.get("event") == "arena" and r.get("ms", 0) >= since_ms]
    if ar and "text_len" in ar[-1]:
        out["layout"] = {"len": ar[-1]["len"], "text_len": ar[-1]["text_len"], "list_len": ar[-1]["list_len"],
                         "text_peak": max(r["text_peak"] for r in ar), "list_peak": max(r["list_peak"] for r in ar),
                         "busy_refused": max(r["busy_refused"] for r in ar)}
    blocks = [r for p, r in rs if p == "SG113" and r.get("event") == "arena_block" and "place" in r]
    if blocks:
        seen, keep = set(), []
        for b in blocks:
            key = (b["size"], b["made_ms"])
            if key in seen:
                continue
            seen.add(key)
            keep.append([b["size"], PLACES[b["place"]] if b["place"] < 3 else b["place"], b["task"],
                         round(b["made_ms"] / 1000, 1), round(b["freed_ms"] / 1000, 1) if b["freed_ms"] else None])
        out["region_blocks"] = keep
    dl = c109.last(rs, "dir_loaded")
    if dl:
        ld = dl.get("loaded") or {}
        out["dir_loaded"] = {"generation": ld.get("generation"), "newest_va": ld.get("newest_va"),
                             "discarded": dl.get("discarded")}
    ups = [r for p, r in rs if r.get("event") == "update" and (r.get("requests") or 0) > 0]
    if ups:
        out["updates"] = [{"kind": u.get("kind"), "bytes": u.get("bytes"), "ms": u.get("start_ms"),
                           "dur_ms": u.get("dur_ms"), "failed_downloads": u.get("failed_downloads")} for u in ups]
    saves = [r for p, r in rs if r.get("event") in ("dir_saved", "dir_save_error")]
    if saves:
        keep = []
        for s in saves:
            h = s.get("save_heap") or {}
            sv = s.get("saved") or {}
            keep.append({"event": s["event"], "deferred_low_memory": s.get("deferred_low_memory"),
                         "psram_before": s.get("psram_before"), "need": s.get("need"),
                         "heap": [h.get("pre_snapshot"), h.get("before"), h.get("peak"), h.get("after")],
                         "save_need": (h["peak"] - h["pre_snapshot"]) if h.get("peak") and h.get("pre_snapshot") else None,
                         "newest_va": sv.get("newest_va"), "generation": sv.get("generation"), "ms": sv.get("ms")})
        out["saves"] = keep
    else:
        out["saves"] = []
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
