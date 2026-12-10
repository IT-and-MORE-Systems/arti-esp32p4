"""#090 public summary of the host twin runs (LAB ONLY).

usage: twin090.py TWIN_DIR OUT_JSON RUN[=ARGS] ...

Reads TWIN_DIR/RUN/out.log of `host-time` and keeps numbers and fixed names:
the twin's clock against the PC reference read at the same moment (err_ms),
the probe rounds (skews relative to the estimate, delays, counts), the reasons
the clock was not ready, readiness and streams. No relay identities, no
addresses, no first-hop hashes.
"""
import json
from pathlib import Path
import sys


def rows(path):
    data = path.read_bytes()
    text = data.decode("utf-16") if data[:2] == b"\xff\xfe" else data.decode("utf-8", "replace")
    for line in text.splitlines():
        if line.startswith("P4TOR {"):
            yield json.loads(line[6:])
        elif line.startswith("rc="):
            yield {"event": "exit", "rc": int(line[3:])}


def summarize(name, args, path):
    out = {"run": name, "args": args, "probe": [], "not_ready": [], "streams": []}
    for r in rows(path):
        e = r.get("event")
        c = r.get("clock") or {}
        if e == "clock_start":
            out["start"] = {"floor_minus_ref_s": round(c["floor_s"] - r["ref_ms"] / 1000), "start": c.get("start"),
                            "start_err_s": round(r["err_ms"] / 1000), "lifted_to_floor": c.get("start_lifted_to_floor"),
                            "stored_floor": bool(r.get("stored_floor")), "snapshot": bool(r.get("snapshot_va")),
                            "liars_s": (r.get("probe") or {}).get("liars_s")}
        elif e == "clock_probe":
            out["probe"].append({"round": r["round"], "tried": r["tried"], "ms": r["ms"], "accepted": r["accepted"],
                                 "reason": r.get("reason"), "ok": sum(1 for x in r["results"] if x.get("ok")),
                                 "lies_s": [x["lab_lie_s"] for x in r["results"] if x.get("lab_lie_s")],
                                 "sources": c.get("sources"), "agree": c.get("agree"), "spread_ms": c.get("spread_ms"),
                                 "offsets_s": sorted(round(o["offset_ms"] / 1000, 1) for o in c.get("obs", [])),
                                 "err_ms": r["err_ms"]})
        elif e == "clock_set":
            out["clock_set"] = {"err_ms": r["err_ms"], "probe_ms": r.get("probe_ms"),
                                "start_minus_estimate_s": c.get("start_minus_estimate_ms") and round(c["start_minus_estimate_ms"] / 1000)}
        elif e in ("clock_not_ready", "not_ready_final", "stream_blocked"):
            out["not_ready"].append({"event": e, "code": r.get("code"), "reason": r.get("reason"), "stage": r.get("stage"),
                                     "tor_client_built": r.get("tor_client_built"), "streams": r.get("streams"),
                                     "floor_minus_ref_s": c.get("floor_s") and round(c["floor_s"] - r["ref_ms"] / 1000),
                                     "clock_minus_floor_s": c.get("utc_ms") and c.get("floor_s") and round(c["utc_ms"] / 1000 - c["floor_s"])})
        elif e == "clock_ready":
            out["clock_ready"] = {"err_ms": r["err_ms"], "waited_ms": r.get("waited_ms"), "floor_raised": r.get("floor_raised")}
        elif e == "ready":
            out["ready"] = {"err_ms": r["err_ms"], "since_start_ms": r.get("since_start_ms")}
        elif e in ("exit_stream", "onion_stream"):
            out["streams"].append({"kind": e.split("_")[0], "http": r.get("http"), "is_tor": r.get("is_tor"), "ms": r.get("ms"),
                                   "err_ms": r["err_ms"]})
        elif e == "stream_error":
            out["streams"].append({"kind": r.get("what"), "error": (r.get("error") or "")[:120]})
        elif e == "final":
            out["final_err_ms"] = r["err_ms"]
        elif e == "exit":
            out["rc"] = r["rc"]
    return out


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    root, dest = Path(sys.argv[1]), Path(sys.argv[2])
    runs = []
    for spec in sys.argv[3:]:
        name, _, args = spec.partition("=")
        runs.append(summarize(name, args, root / name / "out.log"))
    dest.write_text(json.dumps({"experiment": "090", "twin": "host-time (x86_64, Windows), live Tor", "runs": runs}, indent=1) + "\n")
    for r in runs:
        print(r["run"], "rc", r.get("rc"), "set_err", (r.get("clock_set") or {}).get("err_ms"),
              "ready", r.get("ready"), [n["code"] for n in r["not_ready"]])


if __name__ == "__main__":
    main()
