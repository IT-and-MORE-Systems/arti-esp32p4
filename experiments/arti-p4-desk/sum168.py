"""#168 (LAB ONLY): the figures of the series for the report, one block per capture: totals (region peak, refused, escapes,
foreign, internal RAM, watchdog reports, BLOCKED), then every stop with its phase, times, wipe and the next region row, and
the start, save and refresh rows in order. Counts, sizes, times and phase names only; rows are found inside cut lines.
  python -B sum168.py PRIVATE RUN [RUN ...]"""
import json
import re
import sys
from pathlib import Path

DEC = json.JSONDecoder()
KEEP = {
    "tor_start": (), "tor_ready": ("warm", "since_start_ms", "ms"), "start_stopped": ("at", "ms"), "tor_failed": ("error",),
    "start_ceiling_exceeded": ("at",), "dir_loaded": (), "start_work_released": ("ms", "refresh_held"),
    "dir_update_asked": ("ms",), "update": (), "save_slot_done": ("generation", "ms"), "dir_saved": (), "dir_save_cancelled": ("ms",),
    "dir_save_error": ("error",), "dir_save_deferred": ("reason", "dirs_live"), "dir_save_asked": ("ms",),
    "tor_stop": ("ms", "active_at_stop", "active_left", "steps"), "arena_stop": ("stop_rc", "stop_ms"),
    "arena_restart": ("start_rc",), "cancel_returned": ("rc", "took_ms"), "torstart": ("rc",),
    "tor_stopped": ("after", "rc", "ms", "after_stop_return_ms", "seen", "running", "tasks", "threads", "dir_work"),
    "stop_case": ("phase", "stop_rc", "stop_ms", "stopped_ms", "changes_beside_wipe", "wipe_rc"),
    "region_wipe": ("rc", "threads_alive", "not_wiped", "intact", "left_blocks", "left_bytes", "ms"),
    "mode_changed": ("mode", "rc", "ms"), "linkloss": ("phase", "ms"), "tor_thread_end": ("rc",), "torstatus": (),
}


def rows(text):
    for m in re.finditer(r'(SG\d+) (?=\{)', text):
        try:
            r, _ = DEC.raw_decode(text, m.end())
        except ValueError:
            r = None
        if isinstance(r, dict) and "event" in r:
            yield m.start(), r


def short(r):
    ev = r["event"]
    d = {k: r[k] for k in KEEP[ev] if k in r}
    if ev == "dir_loaded":
        x = r.get("loaded") or {}
        d.update(generation=x.get("generation"), slot=x.get("slot"), rejected=x.get("rejected"),
                 compact=bool(x.get("compact")), mds=(x.get("summary") or {}).get("microdescs"))
    elif ev == "dir_saved":
        x, c = r.get("saved") or {}, r.get("compact")
        d.update(generation=x.get("generation"), slot=x.get("slot"), slot_ms=x.get("ms"), forced=r.get("forced"),
                 compact_ms=((c or {}).get("saved") or {}).get("ms") if isinstance(c, dict) else c,
                 compact_error=c.get("error") if isinstance(c, dict) else None)
    elif ev == "update":
        d.update(kind=r.get("kind"), dur_ms=r.get("dur_ms"), failed=r.get("failed_downloads"),
                 stages=[(s["stage"], s["ms"]) for s in (r.get("detail") or {}).get("stages", [])][:12])
    elif ev == "torstatus":
        p = r["public"]
        d.update({k: p[k] for k in ("phase", "blocked", "tor_only", "leak_direct_tcp", "leak_dns", "leak_udp")})
    return d


def main():
    root = Path(sys.argv[1])
    for run in sys.argv[2:]:
        t = (root / "runs" / run / "device.uart").read_bytes().decode("latin1")
        rec = root / "runs" / run / "receipt.json"
        rc = json.loads(rec.read_text()) if rec.exists() else {}
        n = lambda k: [int(x) for x in re.findall(r'"%s":(\d+)' % k, t)]
        reg = [r for _, r in rows(t) if r["event"] == "region"]
        top = lambda k: max((r.get(k, 0) for r in reg), default=None)
        inner = [int(x) for x in re.findall(r'"internal":\[\d+,(\d+)', t) if int(x) >= 10000]
        fx = [(int(a), int(b)) for a, b in re.findall(r'"foreign":(-?\d+),"foreign_exact":(\d)', t)]
        print(f"== {run}: " + json.dumps({
            "panic": rc.get("panic"), "unexplained": rc.get("unexplained_boot"), "boots": len(rc.get("boots", [])),
            "region_rows": len(reg), "peak": top("peak_boot"), "margin": 8000000 - (top("peak_boot") or 0),
            "refused_any": max(n("refused"), default=None), "refused_region": top("refused"), "escaped": top("escaped"),
            "escaped_bytes": top("escaped_bytes"),
            "foreign_exact_rows": sum(b == 1 for _, b in fx), "foreign_exact_nonzero": [a for a, b in fx if b == 1 and a],
            "internal_lowest": min(inner, default=None), "task_wdt": t.count("Task watchdog got triggered"),
            "overflow": t.count("stack overflow") + t.count("Stack protection fault"), "guru": t.count("Guru Meditation"),
            "blocked": sorted({int(x) for x in n("blocked") if x}), "tor_failed": t.count('"event":"tor_failed"'),
            "waits_missed": [s["step"] for s in rc.get("steps", []) if s.get("found") is False]}))
        wipe = False
        for _, r in rows(t):
            ev = r["event"]
            if ev == "phase" and "ms" in r:
                print("   phase", r["phase"], r["ms"])
            elif ev in KEEP:
                print("  ", ev, json.dumps(short(r)))
                wipe = wipe or ev == "region_wipe"
            elif ev == "region" and wipe:
                wipe = False
                print("   region after wipe", json.dumps({k: r.get(k) for k in ("used", "blocks", "largest_free", "peak_boot")}))


if __name__ == "__main__":
    main()
