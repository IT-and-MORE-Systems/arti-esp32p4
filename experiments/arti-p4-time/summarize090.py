"""#090 public summary of the COM8 runs (LAB ONLY).

usage: summarize090.py PRIVATE_090 OUT_JSON

Reads PRIVATE/runs/*/receipt.json (failed runs included) and writes numbers and
fixed names only: the clock error against the runner's reference, the probe
results (skews, delays, counts), readiness, streams, updates. No Guard or
first-hop hashes, no addresses, no relay identities (the board prints none in
its clock rows).
"""
import json
from pathlib import Path
import sys


def probe(ev):
    rows = [r for r in ev if r.get("event") == "clock_probe"]
    return [{"round": r.get("round"), "tried": r.get("tried"), "ms": r.get("ms"), "accepted": r.get("accepted"),
             "reason": r.get("reason"),
             "results": [{k: x.get(k) for k in ("ok", "used", "skew_s", "delay_ms", "error", "kind")} for x in r.get("results", [])],
             "sources": (r.get("clock") or {}).get("sources"), "agree": (r.get("clock") or {}).get("agree"),
             "spread_ms": (r.get("clock") or {}).get("spread_ms"),
             "offsets_s": [round(o["offset_ms"] / 1000, 1) for o in (r.get("clock") or {}).get("obs", [])]} for r in rows]


def session(rec, clock, ev, start, end):
    """One boot of the run (D4 has two)."""
    inside = lambda r: start <= r.get("_t", r.get("s", 0)) < end  # noqa: E731
    cl = [c for c in clock if start <= c["s"] < end]
    e = [r for r in ev if inside(r)]
    pick = lambda name: [c for c in cl if c["event"] == name]  # noqa: E731
    first = lambda name: (pick(name) or [None])[0]  # noqa: E731
    out = {
        "rtc": [{k: r.get(k) for k in ("reset_reason", "kept")} for r in e if r.get("event") == "rtc"],
        "start": first("clock_start"),
        "probe": probe(e),
        "clock_set": first("clock_set"),
        "not_ready": [{k: r.get(k) for k in ("event", "reason", "code", "stage", "ms", "streams", "tor_client_built")}
                      for r in e if r.get("event") in ("clock_not_ready", "not_ready_final", "stream_blocked")],
        "clock_ready": first("clock_ready"),
        "ready": first("ready"),
        "ticks": [{"s": c["s"], "err_ms": c["err_ms"], "ready": c.get("ready")} for c in pick("tick_clock")],
        "soft_reset": first("soft_reset"),
        "diff_overlap": [{k: v for k, v in r.items() if not k.startswith("_")} for r in e if r.get("event") == "diff_overlap"],
    }
    starts = [r for r in e if r.get("event") == "clock_start"]
    if starts:
        st = starts[0]
        out["floor"] = {"stored": bool(st.get("stored_floor")), "snapshot": bool(st.get("snapshot_va")),
                        "rtc": st.get("rtc"), "lab_start": st.get("lab_start")}
    return out


def summarize(rec):
    clock = rec.get("clock", [])
    ev = rec.get("clock_events", [])
    boots = [b["s"] for b in rec.get("boots", [])] or [0.0]
    bounds = boots + [1e12]
    sessions = [session(rec, clock, ev, bounds[i], bounds[i + 1]) for i in range(len(boots))]
    streams = []
    for r in rec.get("streams", []):
        if r["event"] in ("exit_stream", "onion_stream"):
            streams.append({"kind": r["event"].split("_")[0], "tag": r.get("tag"), "http": r.get("http"),
                            "is_tor": r.get("is_tor"), "ms": r.get("ms"), "t": r["_t"]})
        elif r["event"] in ("stream_error", "stream_first_failure"):
            streams.append({"kind": r.get("what"), "tag": r.get("tag"), "event": r["event"], "t": r["_t"],
                            "error": (r.get("error") or "")[:120]})
    updates = [{"kind": u.get("kind"), "bytes": u.get("bytes"), "dur_ms": u.get("dur_ms"),
                "window_peak_mb": round((u.get("window_peak") or 0) / 1e6, 2),
                "watcher_late_max_ms": u.get("watcher_late_max_ms"), "watcher_late_max_diff_ms": u.get("watcher_late_max_diff_ms"),
                "blocking_diffs": u.get("blocking_diffs"), "blocking_diff_ms": u.get("blocking_diff_ms"),
                "zstd_second": u.get("zstd_second"), "failed_downloads": u.get("failed_downloads")} for u in rec.get("updates", [])]
    final = (rec.get("final") or [{}])[-1]
    return {"run": rec["run"], "mode": rec["mode"], "cold": rec["cold"], "attempts": rec.get("attempts", [rec.get("attempt")]),
            "lab_start_offset_s": rec.get("lab_start_offset_s"), "panic": rec["panic"],
            "unexplained_restart": rec["unexplained_restart"], "result": [r.get("status") for r in rec.get("result", [])],
            "sessions": sessions, "streams": streams, "updates": updates,
            "final": {k: final.get(k) for k in ("ok", "failed")},
            "d4": [{k: d.get(k) for k in ("tcp_connects", "udp_other", "dns", "distinct_targets", "in_consensus",
                                            "in_fallbacks_only", "other")} for d in rec.get("d4", [])]}


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    runs = sorted(Path(sys.argv[1], "runs").glob("*/receipt.json"), key=lambda p: json.loads(p.read_text())["attempt"])
    out = [summarize(json.loads(p.read_text())) for p in runs]
    Path(sys.argv[2]).write_text(json.dumps({"experiment": "090", "runs": out}, indent=1) + "\n")
    for r in out:
        s = r["sessions"]
        print(r["run"], "result", r["result"], "ready_err_ms", [x["ready"] and x["ready"]["err_ms"] for x in s],
              "streams_ok", sum(1 for x in r["streams"] if x.get("http") in (200,)), "of", len(r["streams"]))


if __name__ == "__main__":
    main()
