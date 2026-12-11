"""#097 (LAB ONLY): the warm-start profile of one run, from its private capture.

  python -B prof097.py PRIVATE/runs/RUN [...]  -> JSON on stdout

Per run: the Tor profile row at Tor ready (time per part, calls, bytes; the
first time each point was reached; the session's steps, in ms since boot),
the crypto engines' boot row, the phases (ms since boot), and the core's
relay timing: when it started to reconnect, how long the onion stream took to
open, its first and last relay answers before READY. Names, counts and times
only; no address, name, key or text leaves the capture.
"""
import json
import re
import sys
from pathlib import Path

LOG = re.compile(r"[IWE] \((\d+)\) ([A-Za-z_]+): (.*)")


def run(folder):
    lines = (Path(folder) / "device.uart").read_bytes().decode("utf-8", "replace").splitlines()
    out = {"run": Path(folder).name, "prof": None, "hw": None, "phases": [], "core": {}}
    last_log = None
    reconnect = None
    answers = []
    for line in lines:
        m = LOG.search(line)
        if m:
            last_log = int(m.group(1))
            if m.group(2) == "SMP_APP" and "RECONNECT: Starting" in m.group(3) and reconnect is None:
                reconnect = last_log
            if m.group(2) == "SMP_CONT" and "resp" in m.group(3):
                answers.append(last_log)
            continue
        for prefix in ("SG82 {", "SG96 {"):
            if not line.startswith(prefix):
                continue
            try:
                row = json.loads(line[5:])
            except ValueError:
                continue
            ev = row.get("event")
            if ev == "prof" and row.get("tag") == "ready":
                out["prof"] = {k: row[k] for k in ("ms", "parts", "marks", "steps")}
            elif ev == "hw" and row.get("tag") == "boot":
                out["hw"] = {k: v for k, v in row.items() if k != "event"}
            elif ev == "phase" and "phase" in row:
                out["phases"].append([row["phase"], row["ms"]])
            elif ev == "stream_open" and row.get("onion") and row.get("rc") == 0 and "onion_stream" not in out["core"]:
                out["core"]["onion_stream_ms"] = row.get("ms")
                out["core"]["onion_stream_logged_after"] = last_log
    ready = next((ms for p, ms in out["phases"] if p == "ready"), None)
    out["core"]["reconnect_start"] = reconnect
    before = [a for a in answers if ready is None or a <= ready]
    out["core"]["first_answer"] = before[0] if before else None
    out["core"]["last_answer_before_ready"] = before[-1] if before else None
    out["core"]["answers_before_ready"] = len(before)
    return out


if __name__ == "__main__":
    print(json.dumps([run(f) for f in sys.argv[1:]], indent=1))
