"""#086 public run summary: numbers, fixed names and categories only.

Reads the private receipts and UART captures of every run (failed runs
included) and writes one JSON file. Relay labels are replaced by r1, r2, ...;
links, message text, addresses and keys are never read into the output.

usage: summarize086.py PRIVATE_086 OUT.json
"""
import json
from pathlib import Path
import sys

MB = 1e6


def rows(uart):
    out = []
    for raw in uart.read_bytes().split(b"\n"):
        line = raw.strip().decode("utf-8", "replace")
        for prefix in ("SG86 {", "SG82 {", "SG27 {"):
            if line.startswith(prefix):
                try:
                    out.append(json.loads(line[5:]))
                except ValueError:
                    pass
    return out


# Runs that ended without a receipt: what happened, from the runner output and the UART.
NO_RECEIPT = {
    "d5-r1": "fail, PC: the CLI refused its restart (server added twice, UNIQUE constraint); board fine",
    "d6-r1": "fail, PC: Windows reset both CLI WebSocket connections (WinError 64); runner stopped",
    "d2-r1": "fail, PC: the CLI (direct, DNS name) cannot join an invitation that names only the onion address; stopped by hand",
}


def mb(x):
    return None if x is None else round(x / MB, 2)


def memory(mem, updates, saves):
    """E: free PSRAM, largest PSRAM block, internal RAM above idle Wi-Fi, Tor heap."""
    def row(r):
        idle_int, idle_ps = r["idle_wifi"]
        tor = r["tor_heap"][0]
        used_ps = idle_ps - r["psram"][0]
        return {"s": r["s"], "psram_free_mb": mb(r["psram"][0]), "psram_largest_mb": mb(r["psram"][2]),
                "internal_above_idle_kb": round((idle_int - r["internal"][0]) / 1024, 1),
                "tor_heap_mb": mb(tor), "core_and_rest_psram_mb": mb(used_ps - tor), "contacts": r["contacts"]}
    out = {}
    # The start row can be cut by an interleaved Tor row; the first tick (Tor bootstrapping) stands in.
    start = [r for r in mem if r["tag"] == "start"] or [r for r in mem if r["tag"] == "tick"][:1]
    if start:
        out["start"] = row(start[0])
        out["start"]["tag"] = start[0]["tag"]
    with_contacts = [r for r in mem if r["tag"] == "tick" and r["contacts"] > 0]
    if with_contacts:
        out["with_contacts_settled"] = row(with_contacts[-1])
    hs = [r for r in mem if r["tag"] in ("handshake", "scanned", "join", "connected")]
    if hs:
        low = min(hs, key=lambda r: r["psram"][0])
        out["pq_handshake_lowest"] = row(low)
        out["pq_handshake_lowest"]["tor_heap_peak_mb"] = mb(max(r["tor_heap"][2] for r in hs))
    if updates:
        u = updates[-1]
        out["directory_update"] = {"kind": u.get("kind"), "bytes": u.get("bytes"), "dur_ms": u.get("dur_ms"),
                                   "tor_heap_before_mb": mb(u.get("heap_before")),
                                   "tor_heap_peak_mb": mb((u.get("res") or {}).get("phase_peak")),
                                   "tor_heap_after_mb": mb((u.get("res") or {}).get("heap")),
                                   "psram_largest_before_mb": mb(u.get("largest_before")),
                                   "psram_largest_after_mb": mb(u.get("largest_after")),
                                   "psram_min_free_mb": mb(u.get("min_after"))}
    if saves:
        s = saves[-1]
        h = s.get("save_heap") or {}
        out["snapshot_save"] = {"tor_heap_before_mb": mb(h.get("before")), "tor_heap_peak_mb": mb(h.get("peak")),
                                "tor_heap_after_mb": mb(h.get("after")),
                                "written_mb": mb((s.get("saved") or {}).get("written")),
                                "copied_mb": mb((s.get("saved") or {}).get("copied_bytes")),
                                "ms": (s.get("saved") or {}).get("ms")}
    if mem:
        out["lowest"] = {"psram_free_mb": mb(min(r["psram"][1] for r in mem)),
                         "psram_largest_mb": mb(min(r["psram"][2] for r in mem)),
                         "internal_min_free_kb": round(min(r["internal"][1] for r in mem) / 1024, 1),
                         "internal_largest_kb": round(min(r["internal"][2] for r in mem) / 1024, 1),
                         "tor_heap_peak_mb": mb(max(r["tor_heap"][1] for r in mem))}
    return out


def streams(s):
    if not s:
        return None
    names = {k: f"r{i + 1}" for i, k in enumerate(sorted(s.get("circuits_per_relay", {})))}
    s = dict(s)
    s["circuits_per_relay"] = {names[k]: v for k, v in s.get("circuits_per_relay", {}).items()}
    return s


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    runs = []
    for folder in sorted((root / "runs").iterdir(), key=lambda p: p.stat().st_mtime):
        uart = folder / "device.uart"
        rec = json.loads((folder / "receipt.json").read_text()) if (folder / "receipt.json").exists() else None
        r = rows(uart) if uart.exists() else []
        mem = [x for x in r if x.get("event") == "mem"]
        updates = [x for x in r if x.get("event") == "update" and x.get("requests")]
        saves = [x for x in r if x.get("event") in ("dir_saved", "dir_save_error")]
        entry = {"run": folder.name, "receipt": rec is not None}
        if folder.name in NO_RECEIPT:
            entry["outcome"] = NO_RECEIPT[folder.name]
        if rec:
            for k in ("scenario", "image", "attempt", "first_relay_s", "tor_ready_s", "bootstrap_ms", "contact1",
                      "contact2", "contacts", "messages", "once", "d4", "panic", "unexplained_restart", "seconds",
                      "loss_s", "cli_drops", "error", "d2_cli_path", "cli_join_resp", "invite_s"):
                if k in rec:
                    entry[k] = rec[k]
            if isinstance(entry.get("contacts"), dict):
                entry["contacts"] = {k: entry["contacts"].get(k) for k in ("count", "mode", "slots")}
            if isinstance(entry.get("d4"), dict) and isinstance(entry["d4"].get("targets"), dict):
                entry["d4"]["targets"] = {k: v for k, v in entry["d4"]["targets"].items() if not k.startswith("_")}
            entry["boots"] = [b["reset_reason"] for b in rec.get("boots", [])]
            entry["streams"] = streams(rec.get("streams"))
        entry["updates"] = len(updates)
        entry["saves"] = len(saves)
        entry["memory"] = memory(mem, updates, saves)
        runs.append(entry)
    out.write_text(json.dumps({"assignment": "086", "runs": runs}, indent=1))
    print(f"{len(runs)} run(s) -> {out}")


if __name__ == "__main__":
    main()
