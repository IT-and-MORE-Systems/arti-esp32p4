"""#121 (LAB ONLY): the refresh through the card on COM8, in console sessions.

  python -B series121.py PRIVATE PLAN RUN

Plans (image r121a: the save check decides first, a diff's result goes to a
file on the card and is checked and parsed from it):
  first   install with --hold, then the first boot watched to READY
          (`comreset`), rest with the save checks (the text place must stay
          free), and the save if the start applied a diff
  load-late  as load, after a rest window of 14 minutes
  load    no boot: the #115 display load on, a requested update (a diff when
          a newer consensus is out), one wait of at most 20 minutes for the
          save after it, figures, load off, rest
  warm    a warm start from that save (`torphone warm 12288`), figures, rest
A run whose receipt shows a panic, an unexpected boot or (first, warm) no
READY holds the board in the ROM loader (no further boot).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable
LABEL = "r121a"
FIG = ["send:torarena", "sleep:2", "send:mem"]
PLANS = {
    "first": (["comreset", "wait:ready:300", "sleep:10", *FIG, "sleep:70", *FIG, "wait:dir_saved:420", "sleep:20",
               *FIG, "sleep:70", *FIG, "sleep:3"], 15, True),
    "load": (["sleep:5", *FIG, "sleep:2", "send:cpusample on", "send:dispload on 3000 15000", "sleep:20",
              "send:torupdate", "wait:dir_saved:1200", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3",
              "send:dispload off", "sleep:70", *FIG, "sleep:70", *FIG, "sleep:3"], 28, False),
    # load after a rest window of 14 minutes (the save checks at rest; the requested
    # update then falls after the next hourly consensus reached the caches).
    "load-late": (["sleep:5", *FIG, "sleep:420", *FIG, "sleep:420", *FIG, "sleep:2", "send:cpusample on",
                   "send:dispload on 3000 15000", "sleep:20", "send:torupdate", "wait:dir_saved:1200", "sleep:20",
                   *FIG, "sleep:2", "send:torstk", "sleep:3", "send:dispload off", "sleep:70", *FIG, "sleep:70",
                   *FIG, "sleep:3"], 43, False),
    "warm": (["boot:torphone warm 12288", "wait:ready:300", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3",
              "sleep:70", *FIG, "sleep:70", *FIG, "sleep:3"], 10, True),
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
    steps, minutes, ready_needed = PLANS[plan]
    print(json.dumps({"plan": plan, "run": run, "label": LABEL, "at": time.strftime("%H:%M:%S")}), flush=True)
    if plan == "first":
        install(root, LABEL)
    r = subprocess.run([PY, "-B", str(HERE / "console114.py"), str(root), LABEL, run, str(minutes), *steps],
                       capture_output=True, text=True)
    out = r.stdout.strip().splitlines()
    receipt = json.loads(out[-1]) if out else {}
    ready = next((s.get("found") for s in receipt.get("steps", []) if s["step"] == "wait:ready:300"), None)
    print(json.dumps({"run": run, "rc": r.returncode, "panic": receipt.get("panic"),
                      "unexplained": receipt.get("unexplained_boot"), "ready": ready,
                      "end_at": time.strftime("%H:%M:%S")}), flush=True)
    if r.returncode != 0 or receipt.get("panic") or receipt.get("unexplained_boot") or (ready_needed and not ready):
        hold()
        print(json.dumps({"stopped": run, "held": True}), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
