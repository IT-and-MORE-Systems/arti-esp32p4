"""#122 (LAB ONLY): the cold download through the card and the card I/O on COM8.

  python -B series122.py PRIVATE PLAN RUN

Image r122a: a downloaded consensus is decoded while it arrives into a file
on the card (the decoder's window: two 64 KiB pages in RAM, older bytes read
back in 4 KiB blocks, 2 MiB of them cached), checked and parsed from it (#120's
stream); aligned 64 KiB card buffers with card timers; the compact check
decides first; console `cardbench` (#121's writer and reader against #122's on
the same 3.6 MB file) and `sdformat16` (FAT16, 16 KiB clusters).

Plan `all` (one console session, install with --hold first):
  first boot watched to READY (warm: the store from #121), cardbench alone and
  under the #115 load (the card as #121 left it: FAT32, 1 KiB clusters);
  cold A: Tor stopped, `sdformat16`, a cold start without the load, its save;
  cardbench on the new format; cold B: the same under the load, its save;
  a warm start from that save; a requested refresh under the load (at most two
  waits of 20 minutes), its save; load off, rest.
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
LABEL = "r122a"
FIG = ["send:torarena", "sleep:2", "send:mem"]
LOAD_ON = ["send:cpusample on", "send:dispload on 3000 15000"]
FIRST = ["comreset", "wait:ready:300", "sleep:20", *FIG, "sleep:5", "send:cardbench", "wait:card_bench:300", "sleep:5",
         *LOAD_ON, "sleep:10", "send:cardbench", "wait:card_bench:400", "sleep:5", "send:dispload off", "sleep:60", *FIG]
COLD_A = ["sleep:5", "send:torcancelat 0", "sleep:20", "send:sdformat16", "wait:sdformat:120", "sleep:3",
          "boot:torphone warm 12288", "sleep:30", "send:torprio 255 255 0", "sleep:5", "send:torgo", "wait:ready:600",
          "wait:dir_saved:600", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3", "send:cardbench",
          "wait:card_bench:300", "sleep:5"]
COLD_B = ["sleep:5", "send:torcancelat 0", "sleep:20", "send:sdformat16", "wait:sdformat:120", "sleep:3",
          "boot:torphone warm 12288", "sleep:30", *LOAD_ON, "send:torprio 255 255 0", "sleep:10", "send:torgo",
          "wait:ready:600", "wait:dir_saved:600", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3",
          "send:dispload off", "sleep:30", *FIG]
WARM = ["boot:torphone warm 12288", "wait:ready:300", "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3",
        "sleep:60", *FIG]
REFRESH = [*LOAD_ON, "sleep:20", "send:torupdate", "wait:dir_saved:1200", "send:torupdate", "wait:dir_saved:1200",
           "sleep:20", *FIG, "sleep:2", "send:torstk", "sleep:3", "send:dispload off", "sleep:70", *FIG, "sleep:3"]
# After cold B's save (a second console session on the running board, no boot):
# a requested update (a 304 at that hour) makes the `update` row print the last
# card record (the cold download's), then the warm start and the refresh.
AFTER_B = ["sleep:5", "send:dispload off", "sleep:5", *FIG, "send:torupdate", "wait:update:300", "sleep:5"]
PLANS = {
    "all": (FIRST + COLD_A + COLD_B + WARM + REFRESH, 120, True),
    "after-b": (AFTER_B + WARM + REFRESH, 60, False),
    "refresh": (["sleep:5", *FIG] + REFRESH, 50, False),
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
    ready = next((s.get("found") for s in receipt.get("steps", []) if s["step"] == "wait:ready:300"), None)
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
