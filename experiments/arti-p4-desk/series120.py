"""#120 (LAB ONLY): run plans on COM8, one after the other: for each, install
the image with --hold (no boot), then console114.py with the plan's steps
(its first step `comreset` starts the image and its first boot is watched to
READY). Stops at the first run whose receipt shows a panic, an unexpected boot
or a missing READY of the first boot, and then holds the board in the ROM
loader (no further boot).

  python -B series120.py PRIVATE PLAN[,PLAN...]

Plans: cold-A / cold-B (a cold start under the #115 load, the save after it);
save-B (cold-B, then a warm start from that save); save-S (as save-B with the
streaming image r120b, then a requested update under the load, then rest).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable

FIRST = ["comreset", "wait:ready:300", "sleep:10", "send:torarena", "sleep:2", "send:mem"]
COLD = ["sleep:10", "send:torcancelat 0", "sleep:20", "send:sdformat", "wait:sdformat:120", "sleep:3",
        "boot:torphone warm 12288", "sleep:30", "send:cpusample on", "send:dispload on 3000 15000",
        "send:torprio 255 255 0", "sleep:10", "send:torgo", "wait:ready:600", "wait:dir_saved:420",
        "sleep:30", "send:torarena", "sleep:2", "send:mem", "sleep:30", "send:torstk", "sleep:3"]
WARM_AFTER = ["boot:torphone warm 12288", "wait:ready:300", "sleep:20", "send:torarena", "sleep:2", "send:mem",
              "sleep:60", "send:torarena", "sleep:2", "send:mem", "sleep:3"]
# #120 B with the streaming image: after the cold start and its save, a warm
# start from that save (streamed), a requested update under the load, then rest.
WARM_S = ["boot:torphone warm 12288", "wait:ready:300", "sleep:20", "send:torarena", "sleep:2", "send:mem",
          "sleep:2", "send:torstk", "sleep:3", "send:cpusample on", "send:dispload on 3000 15000", "sleep:30",
          "send:torupdate", "wait:dir_saved:1080", "sleep:20", "send:torarena", "sleep:2", "send:mem",
          "sleep:2", "send:torstk", "sleep:3", "send:dispload off", "sleep:120", "send:torarena", "sleep:2",
          "send:mem", "sleep:3"]
# #120 r120c (the fix of section 4.1): a warm start, then a requested update under
# the load and its save; the text place must be free again after every check and save.
WARM_C = ["sleep:60", "send:torarena", "sleep:2", "send:mem", "sleep:2", "send:cpusample on",
          "send:dispload on 3000 15000", "sleep:20", "send:torupdate", "wait:dir_saved:600", "sleep:30",
          "send:torarena", "sleep:2", "send:mem", "sleep:2", "send:torstk", "sleep:3", "send:dispload off",
          "sleep:60", "send:torarena", "sleep:2", "send:mem", "sleep:3"]
PLANS = {
    "warm-C": ("r120c", FIRST + WARM_C, 22),
    "save-S": ("r120b", FIRST + COLD + WARM_S, 60),
    "cold-A": ("r117a", FIRST + COLD, 30),
    "cold-B": ("r120a", FIRST + COLD, 30),
    "save-B": ("r120a", FIRST + COLD + WARM_AFTER, 40),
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
    root = Path(sys.argv[1])
    plans = sys.argv[2].split(",")
    runs = sys.argv[3].split(",")
    for plan, run in zip(plans, runs):
        label, steps, minutes = PLANS[plan]
        print(json.dumps({"plan": plan, "run": run, "label": label, "install_at": time.strftime("%H:%M:%S")}), flush=True)
        install(root, label)
        r = subprocess.run([PY, "-B", str(HERE / "console114.py"), str(root), label, run, str(minutes), *steps],
                           capture_output=True, text=True)
        out = r.stdout.strip().splitlines()
        receipt = json.loads(out[-1]) if out else {}
        first_ready = next((s.get("found") for s in receipt.get("steps", []) if s["step"] == "wait:ready:300"), None)
        print(json.dumps({"run": run, "rc": r.returncode, "panic": receipt.get("panic"),
                          "unexplained": receipt.get("unexplained_boot"), "first_ready": first_ready,
                          "end_at": time.strftime("%H:%M:%S")}), flush=True)
        if r.returncode != 0 or receipt.get("panic") or receipt.get("unexplained_boot") or not first_ready:
            hold()
            print(json.dumps({"stopped": run, "held": True}), flush=True)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
