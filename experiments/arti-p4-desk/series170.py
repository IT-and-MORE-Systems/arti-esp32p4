"""#170 (LAB ONLY): every stop on one image under the #115 load and without it. Console, install and hold are series168.py's; `torstopat`
(also `@start N`: Tor is started and stopped N ms later) and `torlongest` are lab169.c's.

  python -B series170.py PRIVATE PLAN RUN            (SG170=label, default r170a)
  python -B series170.py --draw FILE LOAD_MS IDLE_MS  draws the 20 and 10 random moments: 0 to READY (LOAD_MS, IDLE_MS as measured) plus 60 s

Plans, in the series' order:
  smoke170  install with --hold, `comreset`, READY; then `torlongest` for a start and a save without and with the load. Not counted
  c170      the card store cleared; cold starts in one boot, the load on from the start: stops in dir_consensus, dir_certs (3),
            dir_microdescs (3) and in the first save after a cold start; the last one with its save
  w170      warm, load: READY (3), first_circuit (3), relay_connect (3), dir_stored
  v170      forced saves, load: stopped in the slot part (2), the compact part (2), the snapshot's sort (2)
  r170      20 starts under the load, stopped at the drawn moments (Tor is stopped before: v170 ends so)
  u170      10 starts without the load, stopped at the drawn moments
  n170      without load: five stop/wipe/start cycles, `torupdatefull` with its save
  p170      like the late stop of another plan, with the sampler (SG170_WHERE="WHERE N SAVE"); not counted
"""
import json
import os
import sys
from pathlib import Path
import series168 as s8

s = s8.s
s.LABEL = os.environ.get("SG170", "r170a")
FIG, STK = s.FIG, s.STK
s8.NAMES["at"] = rb'"event":"stop_at"|"event":"stop_at_missed"'
s8.NAMES["longest"] = rb'"event":"longest"'
MOMENTS = Path(__file__).with_name("moments170.json")
ON, OFF = "send:dispload on 3000 15000", "send:dispload off"
READY = "wait:R_ready:900"


def at(where, n=0, save=0, again=1, limit=900):
    return [f"send:torstopat {where} {n} {save} {again}", f"wait:R_at:{limit}", "sleep:4"]


def drawn(name):
    m = json.loads(MOMENTS.read_text())[name] if MOMENTS.exists() else []
    return [x for n in m for x in at("@start", n, again=0, limit=400)]


LONG = ["send:torlongest", "sleep:3"]
RESTART = ["send:torarenastop", READY]


def quick(where, n=0, before=14):
    """#169's: the start reads the stored directory without the load (under it that alone takes 107 s); the load is on well before the stop."""
    return ["sleep:3", OFF, "sleep:1", f"send:torstopat {where} {n} 0 1", f"sleep:{max(before - 4, 1)}", ON, "wait:R_at:600", "sleep:3"]


def in_ready(n, again=1):
    return ["sleep:3", OFF, "sleep:1", f"send:torstopat ready {n} 0 {again}", READY, ON, "wait:R_at:600", "sleep:3"]


def saved(where, n, before=0):
    """A forced save stopped at `where`: the load on before the save (or `before` s into it); the next start without it."""
    if not before:
        return [ON, "sleep:8", f"send:torstopat {where} {n} 1 1", "wait:R_at:600", OFF, READY, "sleep:12"]
    return [f"send:torstopat {where} {n} 1 1", f"sleep:{before}", ON, "wait:R_at:600", OFF, READY, "sleep:12"]


s.PLANS = {
    "smoke170": (["comreset", "wait:R_ready:300", "sleep:12", *FIG, *LONG, *RESTART, "sleep:60", *LONG,
                  "send:torsavenow", "wait:R_saved:400", *LONG, *s.LOAD_ON, "sleep:3", *RESTART, "sleep:30", *LONG,
                  "send:torsavenow", "wait:R_saved:600", "sleep:2", *LONG, *FIG], 30, True),
    "w170": (["comreset", "wait:R_ready:300", "sleep:12", *FIG, "send:cpusample on", *LONG, "send:torstopat ready 8000 0 1", "sleep:1", ON, "wait:R_at:120", "sleep:3",
              *in_ready(15000), *[x for n in (0, 0, 100) for x in quick("first_circuit", n)],
              *[x for n in (0, 500, 1500) for x in quick("relay_connect", n)], *quick("dir_stored", 6000, 1), OFF, READY, "sleep:10", *LONG, *FIG], 45, True),
    "v170": (["sleep:2", OFF, *saved("@slot", 500), *saved("@slot", 5000), *saved("@snap_sort", 10), *saved("@snap_sort", 60),
              *saved("@compact", 2, 9), *saved("@compact", 60, 9), *LONG, *FIG, *STK, "sleep:2"], 50, False),
    "c170": ([*s.CLEAR, *s.LOAD_ON, "send:torprio 255 255 0", "sleep:5", *LONG, "send:torgo", *at("dir_consensus", 15000),
              *[x for n in (300, 1000, 2500) for x in at("dir_certs", n)], *[x for n in (5000, 20000, 45000) for x in at("dir_microdescs", n)],
              OFF, READY, ON, "send:torstopat @slot 2000 0 1", "wait:R_at:900", OFF, READY, "wait:R_saved:900", "sleep:5", *LONG, *FIG, *STK], 75, False),
    "r170": (["sleep:2", "send:cpusample on", ON, "sleep:8", *at("ready", 0, again=0), *drawn("load"), *FIG], 95, False),
    "u170": (["sleep:2", OFF, "sleep:5", *drawn("idle"), "send:torstart", READY, "sleep:10", *FIG], 30, False),
    "n170": (["sleep:2", OFF, "sleep:5", *FIG, *[x for _ in range(5) for x in (*RESTART, "sleep:8", *FIG)],
              "send:torupdatefull", "wait:R_updating:330", "wait:R_update:300", "wait:R_saved:400", "sleep:5", *FIG, *STK, "send:torstatus", "sleep:3"], 30, False),
    "p170": (["sleep:2", "send:torstopprof 1", "sleep:1", *at(*(os.environ.get("SG170_WHERE", "ready 0 0").split())), "send:torstopprof 0", READY, "sleep:3"], 20, False),
}

if __name__ == "__main__":
    if sys.argv[1] == "--console":
        s8.console()
    elif sys.argv[1] == "--draw":
        import secrets
        out = Path(sys.argv[2])
        assert not out.exists(), "drawn once, before the run"
        d = {k: [secrets.randbelow(int(ms) + 60000) for _ in range(n)] for k, ms, n in (("load", sys.argv[3], 20), ("idle", sys.argv[4], 10))}
        out.write_text(json.dumps({"ready_ms": {"load": int(sys.argv[3]), "idle": int(sys.argv[4])}, **d}) + "\n")
        print(out.read_text())
    else:
        s.__file__ = str(Path(__file__).resolve())
        sys.exit(s.main())
