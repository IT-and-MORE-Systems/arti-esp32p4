"""#115 (LAB ONLY): summary of one run's private capture: the start's phases,
every consensus body's timeline (dl_trace), the CPU shares and TCP receive
window while it arrived (SG115 cpu rows), and the stack table (SG115 stack).
Counts and times only; the capture itself stays private.

  python -B sum115.py PRIVATE/runs/RUN [OUT.json]
"""
import json
import sys
from pathlib import Path


def keep_first(pairs):
    # The cpu row has "load" twice (the load's share, then whether it is on).
    d = {}
    for k, v in pairs:
        d[k if k not in d else k + "_on"] = v
    return d


def rows(path):
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        i = line.find("{")
        if i < 0 or not line.startswith("SG"):
            continue
        try:
            yield line[:i].strip(), json.loads(line[i:], object_pairs_hook=keep_first)
        except ValueError:
            continue


def main():
    folder = Path(sys.argv[1])
    out = {"run": folder.name, "phases": [], "bodies": [], "cpu_rows": [], "stacks": [], "settings": {}}
    boot_ms = None
    for tag, r in rows(folder / "device.uart"):
        ev = r.get("event")
        if tag.startswith("SG96") and ev == "phase" and r.get("phase") == "net_link":
            # A new boot: only the last boot of the capture counts.
            out["boots"] = out.get("boots", 0) + 1
            out["phases"], out["bodies"], out["cpu_rows"] = [], [], []
        if tag.startswith("SG96") and ev == "phase":
            out["phases"].append({k: r.get(k) for k in ("phase", "ms", "blocked", "pct")})
        elif ev == "dl_trace":
            w = r.get("wire", [])
            b = r.get("bucket_ms", 2000)
            per10 = [round(sum(w[i:i + 5]) / 10240, 1) for i in range(0, len(w), 5)]
            out["bodies"].append({k: r.get(k) for k in ("total", "ms", "outcome", "fixed", "read_wait_ms", "send_ms",
                                                          "dec_wait_ms", "backlog_max")}
                                 | {"kb_s": round(r.get("total", 0) / 1024 / max(r.get("ms", 1), 1) * 1000, 1),
                                    "kb_s_per_10s": per10, "backlog_max_kib": round(r.get("backlog_max", 0) / 1024, 1),
                                    "bucket_ms": b})
        elif tag.startswith("SG115") and ev == "cpu":
            out["cpu_rows"].append(r)
        elif tag.startswith("SG115") and ev == "stack":
            out["stacks"].append(r)
        elif tag.startswith("SG115") and ev in ("torprio", "dispload"):
            out["settings"][ev] = r
        elif ev == "dl_live":
            out.setdefault("live", []).append(r)
    # CPU shares while a consensus arrived: rows between the first dl_live and the ready/blocked phase.
    live_ms = [x.get("ms") for x in out.get("live", []) if x.get("ms")]
    cpu = out["cpu_rows"]
    def avg(sel, key):
        v = [c.get(key, 0) for c in sel]
        return round(sum(v) / len(v), 1) if v else None
    start_dl = next((p["ms"] for p in out["phases"] if p["phase"] == "dir_consensus"), None)
    end = next((p["ms"] for p in out["phases"] if p["phase"] in ("ready", "blocked") and (start_dl is None or p["ms"] > start_dl)), None)
    sel = [c for c in cpu if (end is None or c["ms"] <= end + 2000) and (start_dl is None or c["ms"] >= start_dl)]
    out["cpu_during_start"] = {k: avg(sel, k) for k in ("rt", "dec", "tor", "load", "idle", "other", "sampler", "wnd_avg")} | {
        "rows": len(sel), "fps": avg(sel, "fps10") and round(avg(sel, "fps10") / 10, 1),
        "rt_prio": sorted({tuple(c.get("rt_prio", [])) for c in sel}),
        "wnd_min": min((c["wnd_min"] for c in sel if c.get("tcp_samples")), default=None),
        "wnd_lt8k_share": round(sum(c.get("wnd_lt8k", 0) for c in sel) / max(1, sum(c.get("tcp_samples", 0) for c in sel)), 3)}
    out["ready_ms"] = next((p["ms"] for p in out["phases"] if p["phase"] == "ready"), None)
    out["blocked"] = [p for p in out["phases"] if p["phase"] == "blocked"]
    del out["cpu_rows"]
    out.pop("live", None)
    text = json.dumps(out, indent=1)
    print(text)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
