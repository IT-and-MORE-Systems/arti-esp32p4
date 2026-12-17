"""#124 (LAB ONLY): the save after a cold start, the refresh and the cold peak
under 8 MB, and the archive's idle gate measured as shipped, on COM8.

  python -B series124.py PRIVATE PLAN RUN

Image r124a: as r123a (the idle gate at Tor's yield points with the C side of
r123b: 1 s starved, at most one sleep per thread per 100 ms; no reactor gate:
exactly the archive's gate), and the directory's policy table finds a policy by
value (#124 step 1), and a due save waits while the directory in use still
misses microdescriptors, at most 300 s (#124 step 2).

Plan `cold` (one console session, install with --hold first):
  first boot watched to READY (warm: the store #123 left on the card);
  cold A: Tor stopped, `sdformat16`, a cold start without the load, its save;
  cold B: the same under the #115 load, its save.
Plan `refresh` (a console session on the running board cold B left, no boot):
the load on, a requested refresh (at most two waits of 20 minutes), its save;
load off. Plan `warm`: a warm start from the newest save.
A receipt with a panic, an unexpected boot or no READY of the first boot holds
the board in the ROM loader.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable
LABEL = __import__("os").environ.get("SG_LABEL", "r124a")
FIG = ["send:torarena", "sleep:2", "send:mem"]
LOAD_ON = ["send:cpusample on", "send:dispload on 3000 15000"]
FIRST = ["comreset", "wait:ready:300", "sleep:20", *FIG, "sleep:5"]
COLD_A = ["sleep:5", "send:torcancelat 0", "sleep:20", "send:sdformat16", "wait:sdformat:120", "sleep:3",
          "boot:torphone warm 12288", "sleep:30", "send:torprio 255 255 0", "sleep:5", "send:torgo", "wait:ready:600",
          "wait:dir_saved:900", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3"]
COLD_B = ["sleep:5", "send:torcancelat 0", "sleep:20", "send:sdformat16", "wait:sdformat:120", "sleep:3",
          "boot:torphone warm 12288", "sleep:30", *LOAD_ON, "send:torprio 255 255 0", "sleep:10", "send:torgo",
          "wait:ready:600", "wait:dir_saved:900", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3",
          "send:dispload off", "sleep:30", *FIG]
WARM = ["boot:torphone warm 12288", "wait:ready:300", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3",
        "sleep:60", *FIG]
# One requested update and one wait of 20 minutes per session (a second session only if no
# new consensus reached the caches: at most two waits).
REFRESH = [*LOAD_ON, "sleep:20", "send:torupdate", "wait:dir_saved:1200",
           "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3", "send:dispload off", "sleep:70", *FIG, "sleep:3"]
PLANS = {
    # #124: the refresh runs on the board cold B left (its directory built from the
    # downloaded texts, as #123's t123c), so the warm start comes after it.
    "cold": (FIRST + COLD_A + COLD_B, 75, True),
    "warm": (["sleep:5", *WARM], 20, False),
    # t124a waited on cold A's `dir_saved` row, which another task's print cut in the
    # capture (console114 does not see a cut row): cold B in its own session.
    "coldb": (COLD_B, 45, False),
    # r124b (SG_LABEL=r124b; the save wait fixed): its first boot watched to READY (a
    # warm start from the newest save), cold C under the load with its save, a warm
    # start from that save.
    "r124b": (FIRST + COLD_B + WARM, 70, True),
    # #124: cold B's save never ran on r124a (the save wait's bug, section 2): on the
    # running r124a board Tor stopped and the card's store cleared (`sdformat16`: no
    # guard state touched), so r124b's first boot holds for `torgo` (no marker) and is
    # cold C under the load; its save; the board then rests for the refresh.
    "prep": (["sleep:5", "send:torcancelat 0", "sleep:20", "send:sdformat16", "wait:sdformat:120", "sleep:3"], 10, False),
    "coldc": (["comreset", "wait:hold:60", "sleep:5", *LOAD_ON, "send:torprio 255 255 0", "sleep:10", "send:torgo",
               "wait:ready:600", "wait:dir_saved:900", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3",
               "send:dispload off", "sleep:30", *FIG], 45, True),
    "refresh": (["sleep:5", *FIG] + REFRESH, 30, False),
}

def install(root, label):
    cfg = json.loads((root / "app.json").read_text())
    cmd = [PY, "-B", str(HERE / "board092.py"), "install", str(root), "--identity-log", cfg["identity_log"],
           "--candidate", str(root / "matched" / label), "--hold"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    with (root / "board.log").open("a") as log:
        log.write(f"{time.time():.0f} install-hold {label} rc={r.returncode} {(r.stdout + r.stderr).strip()[-300:]}\n")
    if r.returncode != 0:
        raise SystemExit(f"install {label} failed")
    (root / "installed.json").write_text(json.dumps({"matched": label}, indent=1))


def hold():
    subprocess.run([PY, "-m", "esptool", "--chip", "esp32p4", "-p", "COM8", "--after", "no-reset", "chip-id"],
                   capture_output=True, text=True, timeout=120)


def main():
    root, plan, run = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    steps, minutes, install_first = PLANS[plan]
    print(json.dumps({"plan": plan, "run": run, "label": LABEL, "at": time.strftime("%H:%M:%S")}), flush=True)
    if install_first:
        install(root, LABEL)
    r = subprocess.run([PY, "-B", str(HERE / "console114.py"), str(root), LABEL, run, str(minutes), *steps],
                       capture_output=True, text=True)
    out = r.stdout.strip().splitlines()
    receipt = json.loads(out[-1]) if out else {}
    ready = next((s.get("found") for s in receipt.get("steps", []) if s["step"].startswith("wait:ready")), None)
    print(json.dumps({"run": run, "rc": r.returncode, "panic": receipt.get("panic"),
                      "unexplained": receipt.get("unexplained_boot"), "ready": ready,
                      "end_at": time.strftime("%H:%M:%S")}), flush=True)
    if r.returncode != 0 or receipt.get("panic") or receipt.get("unexplained_boot") or (install_first and not ready):
        hold()
        print(json.dumps({"stopped": run, "held": True}), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
