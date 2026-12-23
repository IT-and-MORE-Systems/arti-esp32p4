"""#171 (LAB ONLY): the short series on the final image r171a. Console, install, hold, waits and the aimed stops are series170.py's (sampler off).

  python -B series171.py PRIVATE PLAN RUN      (SG171=label, default r171a)
  python -B series171.py --draw FILE           draws the 15 and 10 random moments, half of them before READY (as #170 measured it: 145 s, 31 s)

Plans, in the series' order:
  s171   (installed before with --hold) without load: a stop at READY, then stops 60 to 3,000 ms after a start: guards_load, clock, dir_stored
  w171   warm, load: READY, first_circuit (3), relay_connect (3), dir_stored
  v171   forced saves, load: stopped in the slot part and in the compact part
  c171   the card store cleared; cold starts in one boot, load: dir_consensus, dir_certs (3), dir_microdescs (3), the first save; a last one with its save
  r171   15 starts under the load, stopped at the drawn moments
  u171   10 starts without the load, stopped at the drawn moments
  n171   without load: five stop/wipe/start cycles, `torupdatefull` with its save, a second start asked right after a stop
"""
import json
import sys
from pathlib import Path
import os
os.environ["SG170"] = os.environ.get("SG171", "r171a")
import series170 as p

s8, s = p.s8, p.s
p.MOMENTS = Path(__file__).with_name("moments171.json")
FIG, STK, ON, OFF, READY, at, quick, saved, in_ready = p.FIG, p.STK, p.ON, p.OFF, p.READY, p.at, p.quick, p.saved, p.in_ready
READY_MS = {"load": 145000, "idle": 31000}

s.PLANS = {
    "s171": (["boot:torphone warm 12288", READY, "sleep:12", *FIG, *at("ready", 0, again=0), *[x for n in (60, 250, 600, 1100, 3000) for x in at("@start", n, again=0)],
              "send:torstart", READY, "sleep:8", *FIG], 20, False),
    "w171": (["sleep:2", "send:cpusample on", "send:torstopat ready 0 0 1", "sleep:0", ON, "wait:R_at:120", "sleep:3",
              *[x for n in (0, 0, 100) for x in quick("first_circuit", n)],
              *[x for n in (0, 500, 1500) for x in quick("relay_connect", n)], *quick("dir_stored", 6000, 1), OFF, READY, "sleep:10", *FIG], 40, False),
    "v171": (["sleep:2", OFF, *saved("@slot", 500), *saved("@compact", 2, 9), *FIG, *STK, "sleep:2"], 20, False),
    "c171": ([*s.CLEAR, *s.LOAD_ON, "send:torprio 255 255 0", "sleep:5", "send:torgo", *at("dir_consensus", 15000),
              *[x for n in (300, 1000, 2500) for x in at("dir_certs", n)], *[x for n in (5000, 20000, 45000) for x in at("dir_microdescs", n)],
              OFF, READY, ON, "send:torstopat @slot 2000 0 1", "wait:R_at:900", OFF, READY, "wait:R_saved:900", "sleep:5", *FIG, *STK], 75, False),
    "r171": (["sleep:2", "send:cpusample on", ON, "sleep:8", *at("ready", 0, again=0), *p.drawn("load"), *FIG], 75, False),
    "u171": (["sleep:2", OFF, "sleep:5", *p.drawn("idle"), "send:torstart", READY, "sleep:10", *FIG], 30, False),
    "n171": (["sleep:2", OFF, "sleep:5", *FIG, *[x for _ in range(5) for x in (*p.RESTART, "sleep:8", *FIG)],
              "send:torupdatefull", "wait:R_updating:330", "wait:R_update:300", "wait:R_saved:400", "sleep:5", *FIG,
              *s8.W, *STK, "send:torstatus", "sleep:3"], 35, False),
}
# As #170's W170: the load on well before the stop at READY.
s.PLANS["w171"][0][2:7] = ["send:torstopat ready 8000 0 1", "sleep:1", ON, "wait:R_at:120", "sleep:3"]

if __name__ == "__main__":
    if sys.argv[1] == "--console":
        s8.console()
    elif sys.argv[1] == "--draw":
        import secrets
        out = Path(sys.argv[2])
        assert not out.exists(), "drawn once, before the run"
        d = {}
        for k, start, ready in (("load", 8, 7), ("idle", 5, 5)):
            m = [secrets.randbelow(READY_MS[k]) for _ in range(start)] + [READY_MS[k] + secrets.randbelow(60000) for _ in range(ready)]
            secrets.SystemRandom().shuffle(m)
            d[k] = m
        out.write_text(json.dumps({"ready_ms": READY_MS, **d}) + "\n")
        print(out.read_text())
    else:
        s.__file__ = str(Path(__file__).resolve())
        sys.exit(s.main())
