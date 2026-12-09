"""Write the public #080 run summary from the private COM8 captures.

usage: summarize080.py PRIVATE_080 OUTPUT_JSON

Only allowlisted numeric fields and fixed phase names leave the private
folder: bootstrap milestones, stream results, heap, PSRAM and internal RAM
figures, socket counters, stack high-water marks (task names hashed on the
device, a few well-known ones resolved), reconnect events and the result.
No addresses, identities or raw log lines are copied.
"""
import json
from pathlib import Path
import sys

PHASES = {"connecting", "consensus", "certificates", "microdescriptors", "ready", "blocked"}
RES = ("heap", "heap_peak", "blocks", "connects", "failed", "open", "open_peak", "rx", "tx", "t_ms",
       "dma", "tasks", "epoch", "alloc_fail")
STREAM = ("tag", "ms", "connect_ms", "tls_ms", "bytes", "http", "hops", "is_tor")
KNOWN = ("main", "rejoin", "IDLE0", "IDLE1", "esp_timer", "ipc0", "ipc1", "sys_evt", "Tmr Svc", "sdio_process_rx")


def fnv(name):
    x = 2166136261
    for c in name.encode():
        x = ((x ^ c) * 16777619) & 0xffffffff
    return f"{x:08x}"


NAMES = {fnv(n): n for n in KNOWN}


def res(r):
    out = {k: r[k] for k in RES if isinstance(r.get(k), (int, bool))}
    for k in ("internal", "psram"):
        if isinstance(r.get(k), list):
            out[k] = [int(v) for v in r[k][:3]]
    return out


def run(folder, ids):
    receipt = json.loads((folder / "receipt.json").read_text())
    rows = {"run": folder.name, "image": receipt["image"], "app_sha256": ids[receipt["image"]]["app_sha256"],
            "elf_sha256": receipt["elf_sha256"], "attempt": receipt.get("attempt"), "mode": receipt["mode"],
            "panic": bool(receipt.get("panic")), "status": (receipt.get("result") or {}).get("status"),
            "seconds": receipt.get("seconds"), "milestones": [], "events": [], "stacks": {}, "register_dumps": 0,
            "device": []}
    last = None
    for raw in (folder / "device.uart").read_bytes().decode(errors="replace").replace("\r", "").split("\n"):
        if "register dump" in raw:
            rows["register_dumps"] += 1
        if raw.startswith("SG80 "):
            try:
                r = json.loads(raw[5:])
            except ValueError:
                continue
            e = r.get("event")
            if e == "bootstrap":
                key = (r.get("pct"), r.get("phase"))
                if key != last and r.get("phase") in PHASES:
                    rows["milestones"].append({"ms": r["ms"], "pct": r["pct"], "phase": r["phase"], **res(r["res"])})
                    last = key
            elif e in ("start", "constructed", "bootstrapped", "settle", "summary", "minute", "wlan_loss_requested"):
                row = {"event": e, **{k: r[k] for k in ("ms", "i", "minute", "ok", "failed", "rc", "epoch") if isinstance(r.get(k), int)}}
                if e == "summary":
                    row["largest"] = [int(v) for v in r.get("largest", [])]
                    row["bins"] = [[int(a), int(b)] for a, b in r.get("bins", [])]
                rows["events"].append({**row, "res": res(r.get("res", {}))})
            elif e in ("exit_stream", "onion_stream"):
                rows["events"].append({"event": e, **{k: r[k] for k in STREAM if k in r}, "res": res(r.get("res", {}))})
            elif e == "stream_error":
                # The error text stays private; only the stream kind is published.
                rows["events"].append({"event": e, "what": r.get("what") if r.get("what") in ("exit", "onion") else None,
                                       "res": res(r.get("res", {}))})
        elif raw.startswith("SG52 STACK "):
            _, _, phase, h, free = raw.split()
            name = NAMES.get(h, "task-" + h)
            rows["stacks"].setdefault(name, {}).setdefault(phase, []).append(int(free))
        elif raw.startswith("SG27 {"):
            try:
                r = json.loads(raw[5:])
            except ValueError:
                continue
            if r.get("event") in ("station_lost", "station_reconnected", "reconnect_us", "reconnects", "result",
                                  "station_ip_us") and isinstance(r.get("value", 0), int):
                rows["device"].append({k: r[k] for k in ("event", "value", "status", "rc") if k in r})
    for name, phases in rows["stacks"].items():
        rows["stacks"][name] = {p: sorted(set(v)) for p, v in sorted(phases.items())}
    return rows


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    ids = {p.parent.name: json.loads(p.read_text()) for p in (root / "matched").glob("*/identity.json")}
    ledger = json.loads((root / "attempts.json").read_text())
    out = {"assignment": "080", "lab_only": True, "board_attempts": len(ledger["board"]), "attempt_limit": 20,
           "images": {k: {"app_sha256": v["app_sha256"], "elf_sha256": v["elf_sha256"], "app_bytes": v["app_bytes"]}
                      for k, v in sorted(ids.items())},
           "runs": [run(f, ids) for f in sorted((root / "runs").iterdir()) if (f / "receipt.json").exists()]}
    Path(sys.argv[2]).write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"runs": len(out["runs"]), "attempts": out["board_attempts"]}))


if __name__ == "__main__":
    main()
