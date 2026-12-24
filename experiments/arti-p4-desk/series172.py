"""#172 (LAB ONLY): the series on one image, r172e (sampler off). Console, install, hold, waits and the aimed stops are series170.py's; `xopen`,
`xclose`, `xlist` are lab172.c's, `torfloor161` (the floor raised with the slot, as 0.161.0 did) warm.rs's. A name to open is written {n} (a public
relay's DNS name), {o} (its onion host) or {x} (no such name): PRIVATE/exits172.json, put in as the line is sent; no log or receipt has it.

  python -B series172.py PRIVATE PLAN RUN      (SG172=label, default r172e)
  python -B series172.py --draw FILE           draws the 10 and 8 random moments, half of them before READY (as #170 measured it: 145 s, 31 s)

Plans, in the series' order:
  o172   install with --hold, `comreset`, the first boot until READY; figures
  e172   exits: by name on two ports, three at once, no such name, a refused port, the switch, an onion open while exits are off
  m172   three exit streams open (beside the core's onion streams) during a full refresh and a save; `torupdatefull` asked in a save (2); no such name; the switch
  x172   the stop in dir_stored under the load once more (w172's fell before the load was on); r172's first three moments
  y172   the state 0.161.0 leaves behind once more (b172's save began only after the switch was off)
  b172   with a stored directory that is still valid (run when a newer consensus is out): a refresh's save stopped in the compact part (4) and in
         the slot part (2); then the state 0.161.0 leaves behind (the floor above the directory that loads): the start after it recovers
  w172   warm, load: READY (2), first_circuit (4), relay_connect (4), dir_stored, an exit open that waits (2)
  c172   the card store cleared; cold starts in one boot, load: dir_consensus, dir_certs (2), dir_microdescs (2), the first save; a last one with its save
  r172   10 starts under the load, stopped at the drawn moments
  u172   8 starts without the load, stopped at the drawn moments
  n172   without load: five stop/wipe/start cycles, `torupdatefull` with its save, a second start asked right after a stop
"""
import json
import os
import sys
from pathlib import Path
os.environ["SG170"] = os.environ.get("SG172", "r172e")
import series170 as p

s8, s = p.s8, p.s
p.MOMENTS = Path(__file__).with_name("moments172.json")
FIG, STK, ON, OFF, READY, at, quick, in_ready = p.FIG, p.STK, p.ON, p.OFF, p.READY, p.at, p.quick, p.in_ready
READY_MS = {"load": 145000, "idle": 31000}
s8.NAMES["xopen"] = rb'"event":"xopen"'
s8.NAMES["xlist"] = rb'"event":"xlist"'


def cut(where, n):
    """The save of a directory newer than the stored one, stopped at `where`; the start after it must reach READY."""
    return ["send:torupdatefull", *at(where, n), READY, "sleep:12", *FIG]


def xo(slot, port, name, wait=60000):
    return [f"send:xopen {slot} {port} {wait} {name}", f"wait:R_xopen:{wait // 1000 + 5}", "sleep:1"]


XWAIT = ["send:xopen 7 5223 60000 {n}", "send:torstopat ready 0 0 1", "wait:R_at:120", "sleep:3"]

s.PLANS = {
    "o172": (["comreset", READY, "sleep:15", *FIG, *STK, "send:torstatus", "sleep:2"], 15, True),
    "e172": (["sleep:2", OFF, "send:xlist", *xo(0, 5223, "{n}"), *xo(1, 443, "{n}"), "send:xlist", "sleep:1", "send:xclose 8", "sleep:2",
              "send:xopen 2 5223 60000 {n}", "send:xopen 3 5223 60000 {n}", "send:xopen 4 5223 60000 {n}", "sleep:30", "send:xlist", "sleep:1",
              *xo(5, 5223, "{x}"), *xo(6, 25, "{n}"),
              "send:exitpath off", "sleep:2", "send:xlist", *xo(0, 5223, "{n}"), *xo(1, 5223, "{o}"), "send:xlist", "send:torstatus", "sleep:2",
              "send:exitpath on", "sleep:2", *xo(5, 5223, "{n}"), "send:xlist", "sleep:1", "send:xclose 8", "sleep:2", *FIG], 12, False),
    "m172": (["sleep:2", *FIG, "send:xopen 0 5223 60000 {n}", "send:xopen 1 5223 60000 {n}", "send:xopen 2 443 60000 {n}", "sleep:15", "send:xlist", *FIG,
              "send:torupdatefull", "wait:R_updating:330", "sleep:10", "send:xlist", "wait:R_update:300", "send:xlist", "send:torsavenow", "wait:R_saved:400", "send:xlist", "sleep:2", *FIG, "send:xclose 8", "sleep:5",
              *[x for d in (3, 8) for x in ("send:torsavenow", f"sleep:{d}", "send:torupdatefull", "wait:R_update:400", "sleep:45", *FIG)], *STK,
              *xo(5, 5223, "{x}"), "send:exitpath off", "sleep:2", *xo(0, 5223, "{n}"), "send:xlist", "send:exitpath on", "sleep:2", "send:xlist", "send:torstatus", "sleep:2"], 32, False),
    "b172": (["sleep:2", OFF, *cut("@compact", 2), *cut("@slot", 700), *cut("@compact", 25), *cut("@compact", 80), *cut("@slot", 60), *cut("@compact", 10),
              "send:torfloor161 on", "send:torupdatefull", *at("@compact", 2), "send:torfloor161 off", READY, "wait:R_saved:600", "sleep:5", *FIG, "send:torstatus", "sleep:2"], 60, False),
    "w172": (["sleep:2", "send:cpusample on", "send:torstopat ready 8000 0 1", "sleep:1", ON, "wait:R_at:120", "sleep:3", *in_ready(15000),
              *[x for n in (0, 0, 100, 300) for x in quick("first_circuit", n)], *[x for n in (0, 500, 1500, 3000) for x in quick("relay_connect", n)],
              *quick("dir_stored", 6000), *[x for _ in range(2) for x in (OFF, READY, "sleep:5", ON, "sleep:5", *XWAIT)], OFF, READY, "sleep:10", *FIG], 50, False),
    # w172's stop in dir_stored fell before the load was on (`quick` without #170's third argument): once more, the load on after 1 s.
    "x172": (["sleep:2", "send:cpusample on", "send:torstopat ready 8000 0 1", "sleep:1", ON, "wait:R_at:120", "sleep:3",
              *quick("dir_stored", 6000, 1), OFF, READY, "sleep:10", *FIG,
              # r172's first three drawn moments: they were lost behind a stop left over from b172 (the console's queue of one).
              ON, "sleep:8", *at("ready", 0, again=0), *[x for n in json.loads(p.MOMENTS.read_text())["load"][:3] for x in at("@start", n, again=0, limit=400)],
              OFF, "send:torstart", READY, "sleep:10", *FIG], 35, False),
    # b172's last case on r172e: the save waited 900 s behind a refresh and began after the switch was off again. Once more, with a longer wait.
    "y172": (["sleep:2", OFF, "sleep:15", "send:torfloor161 on", "send:torupdatefull", *at("@compact", 2, limit=1200), "send:torfloor161 off", READY,
              "wait:R_saved:1100", "sleep:5", *FIG, "send:torstatus", "sleep:2"], 45, False),
    "c172": (["comreset", "sleep:20", *s.CLEAR, *s.LOAD_ON, "send:torprio 255 255 0", "sleep:5", "send:torgo", *at("dir_consensus", 15000),
              *[x for n in (300, 2500) for x in at("dir_certs", n)], *[x for n in (5000, 30000) for x in at("dir_microdescs", n)],
              OFF, READY, ON, "send:torstopat @slot 2000 0 1", "wait:R_at:900", OFF, READY, "wait:R_saved:900", "sleep:5", *FIG, *STK], 60, False),
    "r172": (["sleep:2", "send:cpusample on", ON, "sleep:8", *at("ready", 0, again=0), *p.drawn("load"), *FIG], 60, False),
    "u172": (["sleep:2", OFF, "sleep:5", *p.drawn("idle"), "send:torstart", READY, "sleep:10", *FIG], 30, False),
    "n172": (["sleep:2", OFF, "sleep:5", *FIG, *[x for _ in range(5) for x in (*p.RESTART, "sleep:8", *FIG)],
              "send:torupdatefull", "wait:R_updating:330", "wait:R_update:300", "wait:R_saved:400", "sleep:5", *FIG,
              *s8.W, *STK, "send:torstatus", "send:xlist", "sleep:3"], 40, False),
}


def console():
    import run092 as r92
    write0 = r92.Device.write
    names = json.loads((Path(sys.argv[2]) / "exits172.json").read_text())

    def write(self, line):
        for k, v in names.items():
            line = line.replace("{" + k + "}", v)
        write0(self, line)

    r92.Device.write = write
    s8.console()


if __name__ == "__main__":
    if sys.argv[1] == "--console":
        console()
    elif sys.argv[1] == "--draw":
        import secrets
        out = Path(sys.argv[2])
        assert not out.exists(), "drawn once, before the run"
        d = {}
        for k, start, ready in (("load", 5, 5), ("idle", 4, 4)):
            m = [secrets.randbelow(READY_MS[k]) for _ in range(start)] + [READY_MS[k] + secrets.randbelow(60000) for _ in range(ready)]
            secrets.SystemRandom().shuffle(m)
            d[k] = m
        out.write_text(json.dumps({"ready_ms": READY_MS, **d}) + "\n")
        print(out.read_text())
    else:
        s.__file__ = str(Path(__file__).resolve())
        sys.exit(s.main())
