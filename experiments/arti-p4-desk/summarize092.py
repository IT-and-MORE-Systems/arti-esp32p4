"""#092: public summary of the COM8 runs (numbers only; LAB ONLY).

  python summarize092.py PRIVATE OUT.json [STOCK_JSON ...]

Reads PRIVATE/runs/*/receipt.json (written by run092.py) and the ledger, and
writes per run: image, scenario, times, clock (sources, error against the
runner's reference), messages (counts, exactly once, finding 2), streams,
connects (Tor and lwIP: relays only, DNS, UDP besides DHCP), updates, the
snapshot saves, memory. Stock Arti 2.9.0 counts (stock092.py) are copied in.
No identity, address, link, text or hash leaves the private folder.
"""
import json
from pathlib import Path
import statistics
import sys


def mem(rows):
    if not rows:
        return None
    idle_internal, idle_psram = rows[0]["idle"]
    tor_cur = [r["tor_heap"][0] for r in rows]
    # PSRAM in use above idle (free with Ethernet up, before the core and Tor started).
    used_psram = [idle_psram - r["psram"][0] for r in rows]
    return {"psram_free_lowest": min(r["psram"][1] for r in rows),
            "psram_largest_block_lowest": min(r["psram"][2] for r in rows),
            "tor_heap_peak": max(r["tor_heap"][1] for r in rows),
            "tor_heap_last": tor_cur[-1],
            # PSRAM in use above idle minus Tor's heap: the core, wolfSSL, the app's tasks (as in #087).
            "core_and_rest_last": used_psram[-1] - tor_cur[-1],
            "core_and_rest_max": max(u - t for u, t in zip(used_psram, tor_cur)),
            "internal_above_idle_max": max(idle_internal - r["internal"][0] for r in rows),
            "internal_min_free": min(r["internal"][1] for r in rows),
            "alloc_fail": max(r["alloc_fail"] for r in rows)}


def run_row(r):
    msgs = r.get("messages", [])
    d2c = [m["d2c_ms"] for m in msgs if m.get("d2c_ms") is not None]
    c2d = [m["c2d_ms"] for m in msgs if m.get("c2d_ms") is not None]
    once = r.get("once") or {}
    lw = ((r.get("d4") or {}).get("lwip")) or {}
    tg = ((r.get("d4") or {}).get("targets")) or {}
    err = [c["err_ms"] for c in r.get("clock_err", []) if c["event"] != "clock_start"]
    set_err = [c["err_ms"] for c in r.get("clock_err", []) if c["event"] == "clock_set"]
    return {
        "run": r["label"], "scenario": r["scenario"], "image": r["image"], "attempt": r.get("attempt"),
        "tor_ready_s": r.get("tor_ready_s"), "tor_ready": r.get("tor_ready"),
        "clock_set": r.get("clock_set"), "clock_ready": r.get("clock_ready"), "clock_start": r.get("clock_start"),
        "probe_rounds": r.get("probe_rounds"),
        "clock_err_ms": {"at_set": set_err[0] if set_err else None, "min": min(err) if err else None,
                         "max": max(err) if err else None, "rows": len(err)},
        "c1": {"power_on_to_first_message_in_s": r.get("c1_first_message_in_s"),
               "power_on_to_first_message_out_s": r.get("c1_first_message_out_s")} if r["scenario"] == "power" else None,
        "messages": {"exchanges": len(msgs), "both_ok": sum(1 for m in msgs if m.get("ok")),
                     "d2c_ms_median": statistics.median(d2c) if d2c else None, "d2c_ms_max": max(d2c) if d2c else None,
                     "c2d_ms_median": statistics.median(c2d) if c2d else None, "c2d_ms_max": max(c2d) if c2d else None,
                     "d2c_marked_failed_by_core": sum(1 for m in msgs if m.get("d2c_marked_failed")),
                     "by_contact": sorted({m["cli"] for m in msgs})},
        "once": {k: once.get(k) for k in ("c2d_sent", "c2d_once", "c2d_dup", "d2c_sent", "d2c_once", "d2c_dup")}
                | {"missing": once.get("missing")},
        "contact_d": r.get("contact_d"),
        "streams": r.get("streams"),
        "start_connects": {k: (r.get("start_connects") or {}).get(k) for k in ("warm", "at_clock_set", "at_ready", "ready_plus_120s")}
                          if r.get("start_connects") else None,
        "lwip": {k: lw.get(k) for k in ("tcp_connects", "udp_other", "dhcp", "dns", "resolver_refused", "distinct_targets",
                                        "in_consensus", "in_fallbacks_only", "other")} if lw else None,
        "tor_targets": {k: tg.get(k) for k in ("distinct", "in_consensus", "in_fallbacks_only", "other")} if tg else None,
        "updates": r.get("updates"), "dir_saved": [{"s": d["s"], "floor_ok": d["floor_ok"]} for d in r.get("dir_saved", [])],
        "reestimates": r.get("reestimates"), "cable_pull": r.get("cable_pull"),
        "eth": r.get("eth"), "tor_link": r.get("links"),
        "exit_timeouts": sum(1 for e in r.get("tor_errors", []) if e.get("kind") == "operation timed out at exit"),
        "stream_blocked": sum(1 for e in r.get("tor_errors", []) if e.get("event") == "stream_blocked"),
        "memory": mem(r.get("mem_rows")),
        "panic": r.get("panic"), "unexplained_restart": r.get("unexplained_restart"),
        "reset_reasons": [b["reset_reason"] for b in r.get("boots", [])], "seconds": r.get("seconds"),
        "error": r.get("error"), "uart_sha256": r.get("uart_sha256"),
    }


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    runs = []
    for p in sorted((root / "runs").glob("*/receipt.json"), key=lambda p: p.stat().st_mtime):
        runs.append(run_row(json.loads(p.read_text())))
    images = {}
    for d in sorted((root / "matched").iterdir()):
        images[d.name] = json.loads((d / "identity.json").read_text())
    ledger = json.loads((root / "attempts.json").read_text())["board"]
    stock = [json.loads(Path(f).read_text()) for f in sys.argv[3:]]
    data = {"assignment": "092", "core": "SimpleGo 5232f3f (read only)", "arti": "2.9.0 lab (lab092.patch)",
            "images": images, "board_attempts": [e["label"] for e in ledger], "runs": runs, "stock_arti_pc": stock}
    out.write_text(json.dumps(data, indent=1) + "\n")
    print(f"{len(runs)} run(s), {len(ledger)} ledger entries -> {out}")


if __name__ == "__main__":
    main()
