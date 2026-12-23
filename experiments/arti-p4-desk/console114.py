"""#114 (LAB ONLY): scripted console steps on the running desk board, with the
UART capture in PRIVATE/runs/RUN (no reset when the port opens). Steps, in
order:

  send:LINE           write a console line
  boot:LINE           a line that restarts the board (booked in the ledger
                      PRIVATE/attempts.json first, the boot is then expected)
  sleep:S             wait S seconds
  wait:EVENT[:S]      wait up to S seconds (default 600) for a row with that
                      event (SG82/SG92/SG96/SG104 rows; `ready` = phase ready)
  comopen             (first step only) the first open of COM8 after an install
                      resets the board: booked in the ledger, the boot expected
  comreset            (first step only, #119) the board waits in the ROM loader
                      (an install with --hold): booked in the ledger, then EN is
                      pulsed through RTS (DTR low: IO0 high, the app boots) on
                      the open port, so the capture has the whole boot

The run ends after the last step, at MINUTES, or at a panic or an unexpected
boot. The receipt holds the steps' times and outcomes only.

  python -B console114.py PRIVATE LABEL RUN MINUTES STEP [STEP ...]
"""
import json
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run092 as r92  # noqa: E402


def pred(event):
    if event == "ready":
        return lambda r: r.get("event") == "phase" and r.get("phase") == "ready"
    if event.startswith("phase="):   # #167: any phase of the status, e.g. wait:phase=dir_stored:60
        return lambda r: r.get("event") == "phase" and r.get("phase") == event[6:]
    return lambda r: r.get("event") == event


def main():
    root, label, run_label, minutes = Path(sys.argv[1]), sys.argv[2], sys.argv[3], float(sys.argv[4])
    steps = sys.argv[5:]
    r92.require(r92.read(root / "installed.json")["matched"] == label, "image not installed")
    folder = root / "runs" / run_label
    folder.mkdir(parents=True)
    comopen = None
    comreset = False
    if steps and steps[0] == "comopen":
        comopen = r92.reserve(root, f"{run_label}-com-open-reset")
        steps = steps[1:]
    elif steps and steps[0] == "comreset":
        comopen = r92.reserve(root, f"{run_label}-com-reset")
        comreset = True
        steps = steps[1:]
    dev = r92.Device(folder, r92.read(root / "matched" / label / "identity.json"))
    dev.expect_boot = comopen is not None
    if comreset:
        dev.port.dtr = False
        dev.port.rts = True
        time.sleep(0.2)
        dev.port.rts = False
    threading.Thread(target=dev.reader, daemon=True).start()
    t0 = time.monotonic()
    end = t0 + minutes * 60
    done = []
    try:
        for step in steps:
            kind, _, arg = step.partition(":")
            since = dev.now()
            rec = {"step": step, "at_s": round(time.monotonic() - t0, 1)}
            if kind == "send":
                dev.write("")
                time.sleep(0.3)
                dev.write(arg)
            elif kind == "boot":
                rec["ledger"] = r92.reserve(root, f"{run_label}-{arg.replace(' ', '-')}")
                dev.expect_boot = True
                dev.write("")
                time.sleep(0.3)
                dev.write(arg)
            elif kind == "sleep":
                time.sleep(float(arg))
            elif kind == "wait":
                event, _, secs = arg.partition(":")
                limit = min(time.monotonic() + float(secs or 600), end)
                hit = None
                while time.monotonic() < limit and not dev.panic and not dev.unexplained:
                    got = dev.find(pred(event), since)
                    if got:
                        hit = got[0]
                        break
                    time.sleep(1)
                rec["found"] = hit is not None
                rec["after_s"] = round(time.monotonic() - t0 - rec["at_s"], 1)
            else:
                raise SystemExit(f"unknown step {step}")
            done.append(rec)
            print(json.dumps(rec), flush=True)
            if dev.panic or dev.unexplained or time.monotonic() >= end:
                break
    finally:
        dev.stop = True
        time.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()
    out = {"run": run_label, "comopen_ledger": comopen, "steps": done, "panic": dev.panic, "unexplained_boot": bool(dev.unexplained),
           "boots": dev.boots}
    r92.save(folder / "receipt.json", out)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
