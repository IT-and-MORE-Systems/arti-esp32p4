"""#088 public summary of the COM8 runs (LAB ONLY).

usage: summarize088.py PRIVATE_088 OUT_JSON

Reads PRIVATE/runs/*/receipt.json (failed runs included) and writes numbers,
fixed names and the Accept-Encoding bytes only: no Guard or first-hop hashes,
no addresses, no DHCP values (the board never prints them).
"""
import json
from pathlib import Path
import sys

MB = 1e6


def res(row, key):
    return (row.get("res") or {}).get(key)


def streams(rec):
    out = []
    for r in rec["streams"]:
        e = r["event"]
        if e in ("exit_stream", "onion_stream"):
            out.append({"kind": e.split("_")[0], "tag": r.get("tag"), "http": r.get("http"), "ms": r.get("ms"),
                        "connect_ms": r.get("connect_ms"), "hops": r.get("hops"), "t": r["_t"]})
        elif e in ("stream_error", "stream_first_failure"):
            out.append({"kind": r.get("what"), "tag": r.get("tag"), "event": e, "t": r["_t"],
                        "error": (r.get("error") or "")[:120]})
    return out


def update(u):
    """One update row. The stage marks are exact (taken in the update's own code path);
    the window values come from a 1 s watcher that can run late while the diff is applied
    (one executor thread), so its heap_before is kept only as window_heap_before.
    The update peak is the highest peak after the request mark (the request mark's own
    peak covers the time since the previous update, the snapshot save included)."""
    d = u.get("detail") or {}
    stages = d.get("stages") or []
    request = next((s for s in stages if s["stage"] == "request"), None)
    after = stages[stages.index(request) + 1:] if request else stages
    peak_stage = max(after, key=lambda s: s["peak_before"], default=None)
    return {
        "t": u["_t"], "kind": u.get("kind"), "encoding": d.get("encoding"), "bytes": u.get("bytes"),
        "requests": u.get("requests"), "usable": u.get("usable"), "failed_downloads": u.get("failed_downloads"),
        "dur_ms": u.get("dur_ms"), "heap_before": request and request["heap"],
        "window_heap_before": u.get("heap_before"),
        "update_peak": peak_stage and peak_stage["peak_before"],
        "update_peak_stage": peak_stage and peak_stage["stage"],
        "update_ms": stages[-1]["ms"] if request and stages[-1]["stage"] == "complete" else None,
        "window_peak_incl_save": u.get("window_peak"), "heap_after": u.get("heap_after"),
        "psram_free_before": u.get("psram_free_before"), "largest_before": u.get("largest_before"),
        "lowest_free_sampled": u.get("lowest_sampled"), "global_min_free_after": u.get("min_after"),
        "largest_after": u.get("largest_after"), "free_after": u.get("free_after"), "alloc_failed": u.get("alloc_failed"),
        "c_heap": u.get("c_heap"), "streamed_diffs": d.get("streamed"), "decode_failed": d.get("decode_failed"),
        "stages": stages, "decodes": d.get("decodes"),
    }


def run(rec):
    final = rec["final"][0] if rec["final"] else {}
    summary = rec["summary"][0] if rec["summary"] else {}
    dl = rec["dir_loaded"][0]["loaded"] if rec["dir_loaded"] else {}
    return {
        "run": rec["run"], "image": rec["label"], "mode": rec["mode"], "cold": rec["cold"], "attempt": rec["attempt"],
        "started": rec["started"], "boots": rec["boots"], "panic": rec["panic"],
        "unexplained_restart": bool(rec["unexplained_restart"]),
        "result": [{k: r.get(k) for k in ("status", "rc", "alloc_fail", "storage_calls")} for r in rec["result"]],
        "radio": [{k: r.get(k) for k in ("wifi_linked", "c6_enable_gpio", "c6_enable_level")} for r in rec["radio"]],
        "dhcp": [{k: r.get(k) for k in ("type", "len", "fields_set", "options")} for r in rec["dhcp"]],
        "netcount": [{k: v for k, v in r.items() if not k.startswith("_")} for r in rec["netcount"]],
        "d4": [{k: v for k, v in r.items() if not k.startswith("_")} for r in rec["d4"]],
        "udp_other": len(rec["udp_other"]),
        "ready": rec["ready"], "dir_loaded": {k: dl.get(k) for k in ("format", "newest_va", "slot")} if dl else None,
        "warm_start_heap_peak": res(summary, "heap_peak"), "settled_heap_final": res(final, "heap"),
        "streams": streams(rec), "ok": final.get("ok"), "failed": final.get("failed"),
        "slots": [{k: r.get(k) for k in ("slot", "ok", "failed", "recovered", "_t")} for r in rec["slots"]],
        "link": final.get("link"), "eth_link": [{"up": r["up"], "t": r["_t"]} for r in rec["eth_link"]],
        "eth_ip": [{"up": r["up"], "t": r["_t"]} for r in rec["eth_ip"]],
        "tor_link": [{"up": r["up"], "t": r["_t"]} for r in rec["link"]],
        "pull": rec.get("pull"),
        "updates": [update(u) for u in rec["updates"]],
        "saves": [{"t": s["_t"], "event": s["event"], "save_heap": s.get("save_heap"),
                   "ms": (s.get("saved") or {}).get("ms"), "written": (s.get("saved") or {}).get("written"),
                   "deferred_low_memory": s.get("deferred_low_memory"),
                   "psram_free": (res(s, "psram") or [None])[0]} for s in rec["saves"]],
        "accept_encoding": sorted({(q["path"], q["accept_encoding_hex"], q["headers"]) for q in rec["dirreq"]}),
    }


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    runs = [run(json.loads(p.read_text())) for p in sorted((root / "runs").glob("*/receipt.json"),
                                                           key=lambda p: json.loads(p.read_text())["attempt"])]
    attempts = json.loads((root / "attempts.json").read_text())["board"]
    pulls = json.loads((root / "pulls.json").read_text()) if (root / "pulls.json").exists() else []
    data = {"assignment": "088", "board_bootstraps_used": len(attempts), "budget": 30, "cable_pulls": len(pulls),
            "runs": runs}
    out.write_text(json.dumps(data, indent=1, default=list) + "\n")
    print(f"{len(runs)} run(s), {len(attempts)} bootstrap(s), {len(pulls)} cable pull(s)")


if __name__ == "__main__":
    main()
