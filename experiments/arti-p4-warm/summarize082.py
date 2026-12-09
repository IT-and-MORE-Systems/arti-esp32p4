"""Write the public #082 run summary from the private COM8 captures.

usage: summarize082.py PRIVATE_082 OUTPUT_JSON

Only numbers, booleans and fixed names leave the private folder. Guard
fingerprints (SHA-256 of the sampled identities and the confirmed list) are
compared here and published only as match / no match: the state a run loads
against the state the previous run of the same series loaded, and the state
after the first stream against the loaded one. Relay hashes, error texts, addresses
and raw log lines stay private; an error is reduced to a fixed category.
"""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-bootstrap"))
from summarize080 import NAMES, PHASES  # noqa: E402

DROP = {"hash", "first_hop", "sample_ids"}
CATEGORIES = (("alloc", re.compile(r"alloc|memory", re.I)), ("timeout", re.compile(r"timed? ?out", re.I)),
              ("link", re.compile(r"unreachable|link|network", re.I)), ("tls", re.compile(r"tls|end cell", re.I)),
              ("clock", re.compile(r"clock|time bound", re.I)), ("state", re.compile(r"state|guard", re.I)),
              ("flash", re.compile(r"flash|slot|header", re.I)))
TEXT = {"event", "phase", "what", "kind", "op", "mode", "outcome", "status"}
PHASE_NAMES = {"connect", "desc_circ", "desc_fetch", "desc_ensure", "rend_circ", "rend_establish",
               "intro_circ", "introduce", "rend_complete", "intro_rend"}


def category(text):
    for name, rx in CATEGORIES:
        if rx.search(text):
            return name
    return "other"


def clean(v, key=None):
    if isinstance(v, dict):
        return {k: clean(c, k) for k, c in v.items() if k not in DROP}
    if isinstance(v, list):
        if key == "phases":
            return [[p[0] if p[0] in PHASE_NAMES else "other", p[1], p[2], p[3] if p[3] in ("ok", "mark", "err") else "err"]
                    for p in v]
        if key == "rejected":
            return [[p[0], category(p[1]) if p[1] != "no valid header" else "no valid header"] for p in v]
        return [clean(c, key) for c in v]
    if isinstance(v, str):
        if key in ("error", "blocked", "floor_error"):
            return category(v)
        if key in TEXT and len(v) <= 32 and re.fullmatch(r"[A-Za-z0-9_ .%-]*", v):
            return v
        return "text"
    return v


def updates(events):
    """Consensus updates after the start: the resource rows before and after
    each change of the download counters, the lows in between and the stream
    results around it."""
    rows = [e for e in events if isinstance(e.get("res"), dict) and "psram" in e["res"]]
    out, last, since_ready = [], None, False
    for i, e in enumerate(rows):
        since_ready = since_ready or e.get("event") == "ready"
        d = (e.get("observe") or {}).get("dir")
        if d is None:
            continue
        if last is not None and since_ready and d[:2] != last[1][:2]:
            j = last[0]
            span = rows[j:i + 1]
            res = lambda r: {k: r["res"].get(k) for k in ("t_ms", "psram", "alloc_fail", "heap", "failed")}
            out.append({"before": res(rows[j]), "after": res(e), "dir_before": last[1], "dir_after": d,
                        "low_psram_free_now": min(r["res"]["psram"][0] for r in span),
                        "low_psram_watermark": min(r["res"]["psram"][1] for r in span),
                        "low_largest_block": min(r["res"]["psram"][2] for r in span),
                        "alloc_fail_delta": e["res"].get("alloc_fail", 0) - rows[j]["res"].get("alloc_fail", 0),
                        "slot_after": e.get("slot"), "ok_after": e.get("ok"), "failed_after": e.get("failed")})
        last = (i, d)
    return out


def run(folder, ids, previous):
    receipt = json.loads((folder / "receipt.json").read_text())
    out = {"run": folder.name, "image": receipt["image"], "elf_sha256": receipt["elf_sha256"],
           "attempt": receipt.get("attempt"), "mode": receipt["mode"], "panic": bool(receipt.get("panic")),
           "status": (receipt.get("result") or {}).get("status"), "seconds": receipt.get("seconds"),
           "reset": receipt.get("reset"), "host_error": receipt.get("host_error"), "events": [], "milestones": [], "stacks": {}, "flash_jobs": {},
           "wdt_lines": 0, "register_dumps": 0,
           "idle_wifi_internal": None, "internal_extra_peak": None}
    last, loaded = None, None
    for raw in (folder / "device.uart").read_bytes().decode(errors="replace").replace("\r", "").split("\n"):
        if "register dump" in raw:
            out["register_dumps"] += 1
        if "task_wdt" in raw:
            out["wdt_lines"] += 1
        if raw.startswith("SG82 FLASH "):
            j = json.loads(raw[11:])
            k = out["flash_jobs"].setdefault(j["kind"], {"begin": 0, "end": 0, "max_us": 0, "rc_nonzero": 0})
            k[j["op"]] = k.get(j["op"], 0) + 1
            if j["op"] == "end":
                k["max_us"] = max(k["max_us"], j.get("us", 0))
                k["rc_nonzero"] += j.get("rc", 0) != 0
            continue
        if raw.startswith('SG27 {"event":"phase"'):
            try:
                r = json.loads(raw[5:])
            except ValueError:
                continue
            if r.get("phase") == 2:  # station up, Tor not started: the idle Wi-Fi baseline
                out["idle_wifi_internal"] = r.get("internal")
            continue
        if raw.startswith("SG52 STACK "):
            _, _, phase, h, free = raw.split()
            out["stacks"].setdefault(NAMES.get(h, "task-" + h), {}).setdefault(phase, set()).add(int(free))
            continue
        if not raw.startswith("SG82 {"):
            continue
        try:
            r = json.loads(raw[5:])
        except ValueError:
            continue
        e = r.get("event")
        if e == "bootstrap":
            key = (r.get("pct"), r.get("phase"))
            if key != last and r.get("phase") in PHASES:
                out["milestones"].append({"ms": r["ms"], "pct": r["pct"], "phase": r["phase"]})
                last = key
            continue
        row = clean(r)
        if e == "guards_loaded":
            loaded = r.get("hash")
            row["matches_previous_run"] = None if previous is None or loaded is None else loaded == previous
        if e == "guards_after_first_stream":
            row["matches_loaded"] = loaded == r.get("hash") if loaded else None
        out["events"].append(row)
    lows = [e["res"]["internal"][1] for e in out["events"] if isinstance(e.get("res"), dict) and "internal" in e["res"]]
    base = out.get("idle_wifi_internal")
    if lows and base:
        # Internal RAM Tor needs at its peak beyond idle Wi-Fi (minimum free against minimum free).
        out["internal_extra_peak"] = base[1] - min(lows)
    out["updates"] = updates(out["events"])
    out["stacks"] = {n: {p: sorted(v) for p, v in sorted(ph.items())} for n, ph in out["stacks"].items()}
    return out, loaded


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    ids = {p.parent.name: json.loads(p.read_text()) for p in (root / "matched").glob("*/identity.json")}
    ledger = json.loads((root / "attempts.json").read_text())
    runs, previous = [], None
    folders = sorted((f for f in (root / "runs").iterdir() if (f / "receipt.json").exists()),
                     key=lambda f: json.loads((f / "receipt.json").read_text()).get("attempt") or 0)
    for f in folders:
        if json.loads((f / "receipt.json").read_text())["mode"] == "cold":
            previous = None  # a cold start provisions a new Guard state
        row, loaded = run(f, ids, previous)
        previous = loaded or previous
        runs.append(row)
    out = {"assignment": "082", "lab_only": True, "board_attempts": len(ledger["board"]), "attempt_limit": 40,
           "images": {k: {"app_sha256": v["app_sha256"], "elf_sha256": v["elf_sha256"], "app_bytes": v["app_bytes"]}
                      for k, v in sorted(ids.items())},
           "runs": runs}
    Path(sys.argv[2]).write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"runs": len(runs), "attempts": out["board_attempts"]}))


if __name__ == "__main__":
    main()
