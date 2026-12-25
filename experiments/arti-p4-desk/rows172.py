"""#172 (LAB ONLY): the rows of a run that tell its story, short. python -B rows172.py PRIVATE RUN [EVENT,EVENT...]"""
import json
import sys
from pathlib import Path
import sum168

SHOW = {"stop_at_armed", "stop_at", "stop_at_missed", "stop_at_left", "tor_stopped", "state_last", "guards_same", "region_wipe", "phase", "dir_loaded", "dir_saved", "dir_save_cancelled",
        "dir_save_error", "dir_save_asked", "save_slot_done", "floor_161", "floor_161_switch", "update", "xopen", "xlist", "exit_path", "arti_error", "stream_open", "stream_blocked", "start_work_released",
        "dir_save_deferred", "clock_gate", "tor_failed", "start_ceiling_exceeded", "start_stopped", "dir_update_asked"}
DROP = {"save_gaps", "transport", "raised_prio", "ran_at_stop", "res", "flash", "summary", "psram_before", "need", "saved", "save_heap", "steps", "compact"}


def main():
    t = (Path(sys.argv[1]) / "runs" / sys.argv[2] / "device.uart").read_bytes().decode("latin1")
    show = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else SHOW
    for _, r in sum168.rows(t):
        if r.get("event") in show:
            x = {k: v for k, v in r.items() if k not in DROP}
            if r["event"] == "dir_saved":
                x["gen"], x["save_ms"], x["compact"] = r["saved"].get("generation"), r["saved"].get("ms"), str(r.get("compact"))[:90]
            print(json.dumps(x)[:400])


if __name__ == "__main__":
    main()
