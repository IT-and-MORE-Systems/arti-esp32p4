"""#155 (LAB ONLY): one line per boot of a sum155.py result, for the report table. Sizes, counts and times only.
  python -B tab155.py PRIVATE/runs/RUN/sum.json"""
import json
import sys


def save_ms(x):
    if isinstance(x.get("saved"), dict):
        return x["saved"].get("ms")
    c = x.get("compact") or {}
    return (c.get("saved") or {}).get("ms") or c.get("error")


d = json.load(open(sys.argv[1], encoding="utf-8"))
n = min(len(d["r131"]), len(d["rows155"]))
for i, (b, r) in enumerate(zip(d["r131"][-n:], d["rows155"][-n:])):
    ready = [p[1] for p in b["phases"] if p[0] == "ready"]
    eta = b["eta"][-1] if b["eta"] else None
    first = eta["rows"][0] if eta and eta["rows"] else None
    print(json.dumps({
        "boot": i, "peak": b["peak_boot"], "margin": 8000000 - b["peak_boot"], "refused": b["refused"],
        "refused_size": b["refused_size"], "escaped": b["escaped"], "rust_outside_max": b["rust_outside_max"],
        "foreign": b["r133"]["foreign_verdict"], "ready_ms": ready, "blocked": b["blocked"][:2],
        "internal_lowest": b["internal_lowest"], "task_wdt": b["task_wdt"], "overflow": b["overflow"],
        "events": b["events"], "eta_first": first,
        "saves": [save_ms(x) for x in r["dir_saved"]],
        "tor_stop": [(x["ms"], x["active_at_stop"], x["active_left"]) for x in r["tor_stop"]],
        "arena_stop": [(x["stop_rc"], x["stop_ms"]) for x in r["arena_stop"]],
        "hold": [x["refresh_held"] + [x["ms"]] for x in r["start_work_released"]],
        "save_cancelled": len(r["dir_save_cancelled"]),
        "ceiling": [{k: x.get(k) for k in ("card", "card_open_failed", "body_to_card", "transient", "refused")} for x in r["start_ceiling_exceeded"]],
        "region_left": [(x.get("blocks"), x.get("bytes")) for x in b["left"]][-6:]}))
