"""#162 (LAB ONLY): the board series for image r161b (cases O, S, C1, L, P, B; plans first162, probe159, c1full, cyc5, savestop160,
coldstop158). From series161.py; its plans stay available.
#161 (LAB ONLY): the board series for image r161b (x-zstd consensus through the card: the `zstdtest` self test on a
warm board and during a cold start's work; a cold start with a full refresh at READY to show #158 and #160 hold).
From series160.py; its plans stay available.
#160 (LAB ONLY): the board series for image r160a (refresh right after a cold start; stop under load in every part of a save;
plans first, savestop160, probe159, c1, coldstop158). From series159.py.
#159 (LAB ONLY): the board series for image r158b (plans savestop159, c1, cyc5, probe159, coldstop158). From series158.py.
#158 (LAB ONLY): the board series for image r158a (cold start room, full refresh, stop under load; plans fullprobe158, savestop, coldb_b, coldstops). From series157.py.
#157 (LAB ONLY): the board series for image r156a (interrupted save, stopped signal, refresh hold; from series155.py). Plans stopslot, stopcompact added.
#155 (LAB ONLY): the board series for image r154a (stop during refresh/save, refresh right after a cold start; from series151.py). Plans below. #151 (LAB ONLY): the board series for image r150a (generation tags; L with fifteen cycles, A cold); from series147.py, #147: the board series for image r145a (from series143.py, r142b (from series140.py, #140: board series for image r139a on COM8 (#139: TLS wrap, md decode in pieces, ETA while Arti retries; from series140.py, #137: large requests split, sync objects
and SD DMA buffers in the region, ETA by body bytes, leak trace). From series136.py; one plan per case.
Cases: A colda, C refresh (request between 5 and 25 min past the hour), B coldb, D warm,
L leak (fifteen times stop, wipe, start, then torwipe while Tor runs).

  python -B series140.py PRIVATE PLAN RUN [MINUTES | WAIT_S]

Plans, in the series' order:
  first    O: install r133a with --hold, `comreset`; the first boot watched (a panic, a stack
           overflow or an unexpected boot holds the board), a warm start from #132's last save
  colda    A: Tor stopped, `sdformat16`, a cold start without the load, its save
  warm     D: a warm start from the newest save
  idle     no request: the running board captured for MINUTES until C's window
  refresh  C: on the running board, the load on, a requested refresh (one wait), its save
  coldb    B (and E): as colda under the #115 load, its save
  wipe     W: on the running board, `torarenastop` (stop, wipe, start in the same boot),
           then `torwipe` while Tor runs (must be refused)

The console steps run through console114.py in a child process that also finds a
`dir_saved` row another task's print cut in the capture, and that takes FreeRTOS's
stack-overflow line and a stack protection fault as a panic.
A receipt with a panic or an unexpected boot holds the board in the ROM loader.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
PY = sys.executable
LABEL = "r161b"
FIG = ["send:torarena", "sleep:2", "send:mem"]
STK = ["sleep:2", "send:torstk", "sleep:3"]
LOAD_ON = ["send:cpusample on", "send:dispload on 3000 15000"]
CLEAR = ["sleep:5", "send:torcancelat 0", "sleep:20", "send:sdformat16", "wait:sdformat:120", "sleep:3",
         "boot:torphone warm 12288", "sleep:30"]
END = ["wait:ready:600", "wait:dir_saved:900", "sleep:20", *FIG, *STK]
PLANS = {
    "first": (["comreset", "wait:ready:600", "sleep:20", *FIG, *STK, "sleep:90", *FIG, *STK, "sleep:3"], 15, True),
    "colda": ([*CLEAR, "send:torprio 255 255 0", "sleep:5", "send:torgo", *END], 30, False),
    "coldb": ([*CLEAR, *LOAD_ON, "send:torprio 255 255 0", "sleep:10", "send:torgo", *END,
               "send:dispload off", "sleep:30", *FIG], 36, False),
    "refresh": (["sleep:5", *FIG, *LOAD_ON, "sleep:5", "send:torupdate", "wait:dir_saved:1195",
                 "sleep:20", *FIG, *STK, "send:dispload off", "sleep:20", *FIG, "sleep:3"], 24, False),
    "look": (["sleep:2", "wait:dir_saved:300", "sleep:10", *FIG, *STK, "sleep:3"], 7, False),
    "warm": (["sleep:5", "boot:torphone warm 12288", "wait:ready:300", "sleep:20", *FIG, *STK,
              "sleep:60", *FIG], 12, False),
    "leak": (["sleep:5", *FIG, *STK, *[x for _ in range(15) for x in
              ("send:torarenastop", "wait:ready:400", "sleep:20", *FIG, "send:torarena", "sleep:2", *STK)],
              "send:torwipe", "sleep:10", "send:torstatus", "sleep:5", *FIG, *STK, "sleep:3"], 45, False),
    "wipe": (["sleep:5", *FIG, *STK, "send:torarenastop", "wait:ready:400", "sleep:20", *FIG, *STK,
              "send:torwipe", "sleep:10", "send:torstatus", "sleep:5", *FIG, *STK, "sleep:3"], 13, False),
}

RS = lambda wait, ready=400: ["send:torarenastop", f"wait:ready:{ready}", "sleep:15", *FIG]
STOPREF = ["sleep:5", *FIG, *STK]
for d in (3, 8, 15):   # S: a stop d s after the refresh was asked (diff, parse), restart warm
    STOPREF += ["send:torupdate", "wait:dir_update_asked:30", f"sleep:{d}", *RS(0)]
PLANS["stopref"] = (STOPREF + ["sleep:3"], 30, False)
SAVESTOP = ["sleep:5", *FIG]
for d in (60, 90, 120):  # S: a stop d s after the refresh was asked, aiming at its save
    SAVESTOP += ["send:torupdate", "wait:dir_update_asked:30", f"sleep:{d}", *RS(0)]
PLANS["stopsave"] = (SAVESTOP + ["sleep:3"], 30, False)
# S (#157): stops at several offsets after the refresh was asked, aimed at the save's slot part, then its compact part
for name, ds in (("stopslot", (25, 35, 45)), ("stopcompact", (55, 65, 75))):
    st = ["sleep:5", *FIG]
    for d in ds:
        st += ["send:torupdate", "wait:dir_update_asked:30", f"sleep:{d}", *RS(0)]
    PLANS[name] = (st + ["sleep:3"], 30, False)
PLANS["fullprobe"] = (["sleep:5", *FIG, "send:torupdatefull", "wait:dir_saved:420", "sleep:5", *FIG, *STK, "sleep:3"], 12, False)
# S+B (#157): cold start under load; stop 90 s after READY (the save's slot part), restart cold; stop 305 s after READY
# (aimed at the compact part), restart cold; this last cold start under load is B with its save
PLANS["coldstops"] = ([*CLEAR, *LOAD_ON, "send:torprio 255 255 0", "sleep:10", "send:torgo", "wait:ready:900", "sleep:90",
                       "send:torarenastop", "wait:ready:900", "sleep:305", "send:torarenastop", "wait:ready:900",
                       "wait:dir_saved:900", "sleep:20", *FIG, *STK, "send:dispload off", "sleep:30", *FIG, "sleep:3"],
                      75, False)
PLANS["colda_c1"] = ([*CLEAR, "send:torprio 255 255 0", "sleep:5", "send:torgo", "wait:ready:600", "send:torupdate",
                      "wait:dir_saved:900", "sleep:240", *FIG, *STK, "sleep:3"], 36, False)
PLANS["cyc5"] = (["sleep:5", *FIG, *STK, *[x for _ in range(5) for x in
                  ("send:torarenastop", "wait:ready:400", "sleep:20", *FIG, "send:torarena", "sleep:2", *STK)],
                  "sleep:3"], 20, False)

# #158 B: a full consensus refresh on the warm board, the region watched for 6 min afterwards (path selection
# after the refresh refused 256 KiB blocks for 4 min in #157).
PLANS["fullprobe158"] = (["sleep:5", *FIG, "send:torupdatefull", "sleep:60", *FIG, "sleep:60", *FIG, "sleep:120", *FIG,
                          "sleep:120", *FIG, "sleep:60", *FIG, *STK, "sleep:3"], 16, False)
# #158 C (warm, lab save): under the #115 load, a forced save (`torsavenow`) stopped in its slot part, a restart (the
# older complete slot must load), a second forced save stopped near its compact part, a restart, then a forced save
# that completes; load off.
PLANS["savestop"] = (["sleep:5", *FIG, *LOAD_ON, "sleep:10", "send:torsavenow", "sleep:8", *RS(0), "sleep:10",
                      "send:torsavenow", "sleep:26", *RS(0), "sleep:10", "send:torsavenow", "wait:dir_saved:400",
                      "sleep:10", *FIG, *STK, "send:dispload off", "sleep:20", *FIG, "sleep:3"], 30, False)
# #158 A (b): in one boot, two stop/wipe/start cycles, a stop and a wipe, `sdformat16`, then a cold start in the same
# boot (`torstart`), its READY and save.
PLANS["coldb_b"] = (["sleep:5", *FIG, *RS(0), *RS(0), "send:torcancelat 0", "sleep:20", "send:torwipe", "sleep:5", *FIG,
                     "send:sdformat16", "wait:sdformat:120", "sleep:3", "send:torstart", "wait:ready:900",
                     "wait:dir_saved:900", "sleep:20", *FIG, *STK, "sleep:3"], 40, False)

# #158 C (cold, as #157's case): fresh boot, cold start under the #115 load, a stop 90 s after READY (the first save
# running), restart (cold again), its READY and save; load off. Two cold starts.
PLANS["coldstop158"] = ([*CLEAR, *LOAD_ON, "send:torprio 255 255 0", "sleep:10", "send:torgo", "wait:ready:900", "sleep:90",
                         "send:torarenastop", "wait:ready:900", "wait:dir_saved:900", "sleep:20", *FIG, *STK,
                         "send:dispload off", "sleep:30", *FIG, "sleep:3"], 50, False)

# #159 S (warm, no load): `torsavenow` stopped 8 s later (slot part), restart (the older complete slot must load with its
# compact file), `torsavenow` stopped 27 s later (compact part: the save is about 30 s, its compact part the last 5 s),
# restart, a last forced save that completes.
PLANS["savestop159"] = (["sleep:5", *FIG, "send:torsavenow", "sleep:8", *RS(0), "sleep:10", "send:torsavenow", "sleep:27", *RS(0),
                         "sleep:10", "send:torsavenow", "wait:dir_saved:400", "sleep:10", *FIG, *STK, "sleep:3"], 30, False)
# #159 S, second try: the save takes 22 s here (compact part 17.9 to 22.4 s after the ask): stops 19 s and 21 s after torsavenow
PLANS["savestop159b"] = (["sleep:5", *FIG, "send:torsavenow", "sleep:19", *RS(0), "sleep:10", "send:torsavenow", "sleep:21",
                          *RS(0), "sleep:10", *FIG, *STK, "sleep:3"], 15, False)
# #159 P: a full refresh on the warm board, watched 10 minutes
PLANS["probe159"] = (["sleep:5", *FIG, "send:torupdatefull", "sleep:60", *FIG, "sleep:120", *FIG, "sleep:120", *FIG,
                      "sleep:120", *FIG, "sleep:180", *FIG, *STK, "sleep:3"], 14, False)
# #159 C1: cold start, a refresh asked right after READY, the save of the cold start, then the refresh's own
PLANS["c1"] = ([*CLEAR, "send:torprio 255 255 0", "sleep:5", "send:torgo", "wait:ready:600", "send:torupdate",
                "wait:dir_saved:900", "sleep:240", *FIG, *STK, "sleep:3"], 36, False)

# #160 B (warm, under the #115 load): three forced saves stopped in their slot part (5, 12 and 20 s after `torsavenow`),
# one stopped 1 s after its slot part was done (`save_slot_done`: the compact part), each followed by a warm restart;
# a last forced save that completes; load off.
SS160 = ["sleep:5", *FIG, *LOAD_ON, "sleep:10"]
for d in (5, 12, 20):
    SS160 += ["send:torsavenow", f"sleep:{d}", *RS(0), "sleep:10"]
SS160 += ["send:torsavenow", "wait:save_slot_done:300", "sleep:1", *RS(0), "sleep:10",
          "send:torsavenow", "wait:dir_saved:400", "sleep:10", *FIG, *STK, "send:dispload off", "sleep:20", *FIG, "sleep:3"]
PLANS["savestop160"] = (SS160, 40, False)
# #160 A: as c1, the refresh right after READY a full one (`torupdatefull`: the whole consensus with the cold start's
# directory live; a plain refresh found nothing newer in C1160), the cold start's save, the refresh, 5 min watched.
PLANS["c1full"] = ([*CLEAR, "send:torprio 255 255 0", "sleep:5", "send:torgo", "wait:ready:600", "send:torupdatefull",
                    "wait:dir_saved:900", "sleep:300", *FIG, *STK, "sleep:3"], 36, False)
# #160 B (cold, same boot as B160 after its first cold start stopped BLOCKED): the load on, a restart (`torarenastop`:
# stop, wipe, the next start is cold: no slot), its READY, a stop 90 s later in its first save (`torcancelat 0`: no
# restart, the start budget is used up), figures, load off.
PLANS["coldstop160"] = (["sleep:3", "send:dispload off", "sleep:5", *LOAD_ON, "send:torprio 255 255 0", "sleep:10",
                         "send:torarenastop", "wait:ready:900", "sleep:90", "send:torcancelat 0", "sleep:20", *FIG, *STK,
                         "send:dispload off", "sleep:20", *FIG, "sleep:3"], 30, False)
# #160: the first boot after an install that stopped before its console (no second install)
PLANS["boot160"] = (PLANS["first"][0], 15, False)
# #162 O: install r161b with --hold, `comreset`, the first boot watched (warm if the card has a complete slot)
PLANS["first162"] = (["comreset", "wait:ready:600", "sleep:20", *FIG, *STK, "sleep:3"], 10, True)


# #161: the self test (`zstdtest`): the synthetic frame in the image written to the card and decoded through the card path.
ZT = ["send:zstdtest", "wait:zstd_selftest:600", "sleep:5", *FIG]
# The card holds no complete slot after #160 (B160b's first save was stopped): this first boot is a cold start. At its
# READY a full refresh (`torupdatefull`, #160's case A), the cold start's save, the refresh (5 min), then the self test on
# the running board (directory live: the 512 KiB cache).
PLANS["first161"] = (["comreset", "wait:ready:600", "send:torupdatefull", "wait:dir_saved:900", "sleep:300", *FIG, *STK,
                      *ZT, *STK, "sleep:3"], 45, True)
# #161: a cold start with the self test sent 3 s after `torgo` (during the start's work: circuits, consensus download), then
# its READY and save.
PLANS["coldz"] = ([*CLEAR, "send:torprio 255 255 0", "sleep:5", "send:torgo", "sleep:3", *ZT, "wait:ready:600",
                   "wait:dir_saved:900", "sleep:20", *FIG, *STK, "sleep:3"], 36, False)
# #161: the self test again on the running board (no start).
PLANS["zt"] = (["sleep:3", *FIG, *ZT, *STK, "sleep:3"], 12, False)
# #161: a warm start (fresh boot) and the self test after READY.
PLANS["warmz"] = (["sleep:5", "boot:torphone warm 12288", "wait:ready:300", "sleep:20", *FIG, *ZT, *STK, "sleep:3"], 15, False)


def console():
    """Child process: console114 with `dir_saved` also found in the raw capture."""
    import console114
    import run092 as r92
    write, find, line0 = r92.Device.write, r92.Device.find, r92.Device.line

    def watched_line(self, line, ref_ms):
        if "stack overflow" in line or "Stack protection fault" in line:
            self.panic = True
        line0(self, line, ref_ms)

    r92.Device.line = watched_line

    def marked_write(self, line):
        if line in ("torgo", "torupdate", "torupdatefull", "torarenastop", "torstart", "torsavenow", "zstdtest") or line.startswith("torphone"):
            self.mark = self.out.tell()
        write(self, line)

    def raw_find(self, pred, since=0.0):
        if pred({"event": "phase", "phase": "ready"}) and not pred({"event": "dir_saved"}):
            hit = find(self, pred, since)
            if hit or getattr(self, "mark", None) is None:
                return hit
            with open(self.out.name, "rb") as f:   # #138: a `ready` row cut by another task's print
                f.seek(self.mark)
                return [{"event": "phase", "phase": "ready"}] if b'"event":"phase","phase":"ready"' in f.read() else []
        if not pred({"event": "dir_saved"}):
            return find(self, pred, since)
        with open(self.out.name, "rb") as f:
            f.seek(getattr(self, "mark", 0))
            return [{"event": "dir_saved"}] if b'"event":"dir_saved"' in f.read() else []

    r92.Device.write, r92.Device.find = marked_write, raw_find
    sys.argv = [sys.argv[0], *sys.argv[2:]]
    console114.main()


def install(root):
    cfg = json.loads((root / "app.json").read_text())
    cmd = [PY, "-B", str(HERE / "board092.py"), "install", str(root), "--identity-log", cfg["identity_log"],
           "--candidate", str(root / "matched" / LABEL), "--hold"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    with (root / "board.log").open("a") as log:
        log.write(f"{time.time():.0f} install-hold {LABEL} rc={r.returncode} {(r.stdout + r.stderr).strip()[-300:]}\n")
    if r.returncode != 0:
        raise SystemExit(f"install {LABEL} failed")
    (root / "installed.json").write_text(json.dumps({"matched": LABEL}, indent=1))


def hold():
    subprocess.run([PY, "-m", "esptool", "--chip", "esp32p4", "-p", "COM8", "--after", "no-reset", "chip-id"],
                   capture_output=True, text=True, timeout=120)


def main():
    root, plan, run = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    if plan == "idle":
        n = int(sys.argv[4])
        PLANS["idle"] = ([*FIG, *["sleep:295", *FIG] * (n // 5), "sleep:%d" % (n % 5 * 60 + 3)], n + 4, False)
    if plan == "refresh" and len(sys.argv) > 4:
        wait_s = int(sys.argv[4])
        PLANS["refresh"] = ([f"sleep:{wait_s}", *PLANS["refresh"][0]], PLANS["refresh"][1] + wait_s // 60 + 1, False)
    steps, minutes, install_first = PLANS[plan]
    print(json.dumps({"plan": plan, "run": run, "label": LABEL, "at": time.strftime("%H:%M:%S")}), flush=True)
    if install_first:
        install(root)
    r = subprocess.run([PY, "-B", __file__, "--console", str(root), LABEL, run, str(minutes), *steps],
                       capture_output=True, text=True)
    out = r.stdout.strip().splitlines()
    receipt = json.loads(out[-1]) if r.returncode == 0 and out else {}
    waits = {s["step"]: [s.get("found"), s.get("after_s")] for s in receipt.get("steps", []) if s["step"].startswith("wait:")}
    print(json.dumps({"run": run, "rc": r.returncode, "panic": receipt.get("panic"),
                      "unexplained": receipt.get("unexplained_boot"), "waits": waits,
                      "err": r.stderr.strip()[-600:] if r.returncode else "",
                      "end_at": time.strftime("%H:%M:%S")}), flush=True)
    if r.returncode != 0 or receipt.get("panic") or receipt.get("unexplained_boot"):
        hold()
        print(json.dumps({"stopped": run, "held": True}), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "--console":
        console()
    else:
        sys.exit(main())
