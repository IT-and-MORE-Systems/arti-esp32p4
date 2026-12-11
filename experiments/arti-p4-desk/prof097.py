"""#097/#098 (LAB ONLY): the warm-start profile of one run, from its private capture.

  python -B prof097.py PRIVATE/runs/RUN [...]  -> JSON on stdout

Per run: the Tor profile row at Tor ready (time per part, calls, bytes; the
first time each point was reached; the session's steps, in ms since boot),
the crypto engines' boot row, the phases (ms since boot), and the relay
timing on the same time line (esp_timer, ms since the app started):

  core_start     the core's "Connecting to relay..." status (it then opens)
  onion streams  each open to an onion host: end (`at`, #098 rows), duration,
                 result, isolation group (the warm-up and the core share one)
  warmup         the Tor side's warm-up opens (#098)
  first_answer   the core's first relay answer; its log clock runs from the
                 CPU reset, so the offset is taken from the `clocks` row
                 (#098) or, for older runs, from the status that the core
                 prints right before its "RECONNECT: Starting" log line
  ready          the READY phase (relay online)

#099: `download` sums the directory requests per kind (consensus, certificates,
microdescriptors): count, bytes on the wire and decoded, first start and last
end, time to the headers, in the body, decoding; and the rounds (start, all
responses in, applied, usable) from the timeline events.

#100: `clock` lists the clock probe rounds (round, kind, candidates tried,
replacements, results as kind and outcome, time) and `stale` the consensus
refusals under the device's floor (`stale_refused`, `stale_let_through`
events: seconds below the floor, count) and `clock_not_ready` codes.

Names, counts and times only; no address, name, key or text leaves the capture.
"""
import json
import re
import sys
from pathlib import Path

LOG = re.compile(r"[IWE] \((\d+)\) ([A-Za-z_]+): (.*)")


def run(folder):
    lines = (Path(folder) / "device.uart").read_bytes().decode("utf-8", "replace").splitlines()
    # #099: a cold start's capture begins before its restart: only the last boot counts.
    boots = [i for i, line in enumerate(lines) if line.startswith('SG27 {"event":"boot"')]
    if boots:
        lines = lines[boots[-1]:]
    out = {"run": Path(folder).name, "prof": None, "hw": None, "phases": [], "relay": {}, "clock": [], "stale": []}
    connecting, reconnect_log, answers, onion, warmup = [], [], [], [], None
    offset = None
    for line in lines:
        if '"event":"clock_probe"' in line or '"event":"clock_not_ready"' in line:
            try:
                row = json.loads(line[line.index("{"):])
            except ValueError:
                row = None
            if row and row.get("event") == "clock_probe":
                out["clock"].append({"round": row.get("round"), "kind": row.get("kind"), "tried": row.get("tried"),
                                     "replacements": row.get("replacements"), "ms": row.get("ms"),
                                     "since_origin_ms": row.get("since_origin_ms"), "accepted": row.get("accepted"),
                                     "results": [[r.get("kind"), "ok" if r.get("ok") else (r.get("error") or r.get("launched")),
                                                  r.get("delay_ms") or r.get("ms") or r.get("at_ms")] for r in row.get("results", [])]})
            elif row:
                out["stale"].append(["clock_not_ready", row.get("code")])
            continue
        m = LOG.search(line)
        if m:
            t = int(m.group(1))
            if m.group(2) == "SMP_APP" and "RECONNECT: Starting" in m.group(3):
                reconnect_log.append(t)
            if m.group(2) == "SMP_CONT" and "resp" in m.group(3):
                answers.append(t)
            continue
        for prefix in ("SG82 {", "SG96 {", "SG92 {", "SG98 {"):
            if not line.startswith(prefix):
                continue
            try:
                row = json.loads(line[5:])
            except ValueError:
                continue
            ev = row.get("event")
            if ev == "prof" and row.get("tag") == "ready":
                out["prof"] = {k: row[k] for k in ("ms", "parts", "marks", "steps")}
                out["download"] = download(row.get("reqs") or [], row.get("events") or [])
                out["stale"] += [[n, ms, a, b] for n, ms, a, b in row.get("events") or [] if n.startswith("stale_")]
            elif ev == "hw" and row.get("tag") == "boot":
                out["hw"] = {k: v for k, v in row.items() if k != "event"}
            elif ev == "phase" and "phase" in row and prefix == "SG96 {":
                out["phases"].append([row["phase"], row["ms"]])
            elif ev == "stream_open" and row.get("onion"):
                onion.append({k: row.get(k) for k in ("at", "ms", "rc", "group")})
            elif ev == "warmup":
                warmup = row.get("tries")
            elif ev == "status" and str(row.get("text", "")).startswith("Connecting to relay"):
                connecting.append(row["ms"])
            elif ev == "clocks":
                offset = row["log_ms"] - row["timer_ms"]
    if offset is None and connecting and reconnect_log:
        offset = reconnect_log[0] - connecting[0]
        out["relay"]["offset_from"] = "status before RECONNECT"
    ready = next((ms for p, ms in out["phases"] if p == "ready"), None)
    tor_ready = None
    if out["prof"]:
        tor_ready = next((ms for n, ms in out["prof"]["steps"] if n == "tor_ready"), None)
    first = [a - offset for a in answers if offset is not None and (ready is None or a - offset <= ready)]
    out["relay"].update({
        "log_minus_timer_ms": offset,
        "tor_ready": tor_ready,
        "core_start": connecting[0] if connecting else None,
        "onion_streams": onion[:4],
        "warmup": warmup,
        "first_answer": first[0] if first else None,
        "answers_before_ready": len(first),
        "ready": ready,
    })
    return out


KINDS = ["consensus", "certs", "microdescs", "other"]


def download(reqs, events):
    """#099: per kind and per round (see the module docs)."""
    kinds = {}
    for k, enc, status, start, hdr, body, dec, wire, out in reqs:
        d = kinds.setdefault(KINDS[min(k, 3)], {"n": 0, "enc": enc, "wire": 0, "out": 0, "first_start": start,
                                                 "last_end": 0, "headers_ms": [], "body_ms": [], "decode_ms": 0})
        d["n"] += 1
        d["wire"] += wire
        d["out"] += out
        d["first_start"] = min(d["first_start"], start)
        d["last_end"] = max(d["last_end"], start + hdr + body)
        d["headers_ms"].append(hdr)
        d["body_ms"].append(body)
        d["decode_ms"] += dec
    for d in kinds.values():
        for f in ("headers_ms", "body_ms"):
            v = sorted(d[f])
            d[f] = {"min": v[0], "median": v[len(v) // 2], "max": v[-1], "sum": sum(v)} if v else None
    rounds = []
    for name, ms, a, b in events:
        if name == "round_start":
            rounds.append({"kind": KINDS[min(a, 3)], "start": ms, "docs": b})
        elif rounds and name in ("round_fetched", "round_applied", "usable_in_round"):
            rounds[-1][name.replace("round_", "")] = ms
            if name == "usable_in_round":
                rounds[-1]["usable_after_responses"] = b
    fetch = [(n, ms, a) for n, ms, a, _ in events if n in ("fetch_start", "fetch_end")]
    return {"kinds": kinds, "rounds": rounds, "fetch_events": len(fetch)}


if __name__ == "__main__":
    print(json.dumps([run(f) for f in sys.argv[1:]], indent=1))
