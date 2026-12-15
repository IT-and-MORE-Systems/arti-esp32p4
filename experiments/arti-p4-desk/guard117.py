"""#117 (LAB ONLY): run console114.py and, if the run ends on a panic or an
unexpected boot, hold the board in the ROM loader at once (a reset into the
loader with esptool `--after no-reset`; nothing is written), so that a boot
loop never keeps running unwatched (#115 r115c).

  python -B guard117.py PRIVATE LABEL RUN MINUTES STEP [STEP ...]

Exit status: console114's, or 3 when the board was held.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def hold():
    cmd = [sys.executable, "-m", "esptool", "--chip", "esp32p4", "--port", "COM8",
           "--before", "default-reset", "--after", "no-reset", "flash-id"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    ok = r.returncode == 0
    print(json.dumps({"event": "held_in_rom_loader", "ok": ok}), flush=True)
    return ok


def main():
    root, run_label = Path(sys.argv[1]), sys.argv[3]
    rc = subprocess.call([sys.executable, "-B", str(HERE / "console114.py")] + sys.argv[1:])
    rec = root / "runs" / run_label / "receipt.json"
    bad = True
    if rec.exists():
        r = json.loads(rec.read_text(encoding="utf-8"))
        bad = bool(r.get("panic") or r.get("unexplained_boot"))
    if bad:
        hold()
        sys.exit(3)
    sys.exit(rc)


if __name__ == "__main__":
    main()
