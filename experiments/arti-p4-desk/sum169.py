"""#169 (LAB ONLY): every stop of the series: where it was aimed, the phase it hit, times, steps, what ran across it, the save's
look, the wipe and the next start's directory. Counts, times and phase names only.
  python -B sum169.py PRIVATE RUN [RUN ...]"""
import json
import sys
from pathlib import Path
import sum168


def main():
    root = Path(sys.argv[1])
    for run in sys.argv[2:]:
        print("==", run)
        t = (root / "runs" / run / "device.uart").read_bytes().decode("latin1")
        stop = {}
        for _, r in sum168.rows(t):
            ev = r["event"]
            if ev == "tor_stop":
                g = r.get("save_gaps") or {}
                stop = {"steps": r.get("steps"), "seen": [g.get("stop_seen_ms"), g.get("stop_part")], "gaps": g.get("max_ms"), "raised": r.get("raised_prio")}
            elif ev == "tor_stopped":
                stop["stopped"] = {k: r.get(k) for k in ("rc", "ms", "after_stop_return_ms", "seen", "polls", "tasks_only", "tasks_only_ms")}
            elif ev == "region_wipe":
                stop["wipe"] = [r.get(k) for k in ("rc", "not_wiped", "intact", "threads_alive")]
            elif ev in ("stop_at", "arena_restart"):
                print(f"\n{ev} {r.get('where')} n={r.get('n')} phase={r.get('phase')} off={r.get('off')} stop={r.get('stop_ms')} "
                      f"STOPPED={r.get('stopped_ms') or (stop.get('stopped') or {}).get('ms')} reaped={r.get('reaped')}")
                print("   ran", json.dumps(r.get("ran_at_stop")))
                print("  ", json.dumps(stop))
                stop = {}
            elif ev in ("stop_at_missed", "stop_at_left", "stop_off", "tor_failed", "dir_save_error", "dir_save_cancelled", "start_ceiling_exceeded"):
                print("  ", json.dumps({k: v for k, v in r.items() if k not in ("res", "flash", "save_heap", "region")})[:300])
            elif ev in ("dir_loaded", "dir_saved", "tor_ready", "update"):
                print("  ", ev, json.dumps(sum168.short(r))[:300])


if __name__ == "__main__":
    main()
