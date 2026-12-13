"""#109: listen to the running desk board (no reset, no bootstrap) until it
saves its directory (a `dir_saved` row) or MINUTES pass. The UART capture
stays in PRIVATE/runs/RUN; the summary prints sizes and times only.

  python -B attach109.py PRIVATE LABEL RUN MINUTES
"""
import json
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run092 as r92  # noqa: E402


def main():
    root, label, run_label, minutes = Path(sys.argv[1]), sys.argv[2], sys.argv[3], float(sys.argv[4])
    r92.require(r92.read(root / "installed.json")["matched"] == label, "image not installed")
    folder = root / "runs" / run_label
    folder.mkdir(parents=True)
    dev = r92.Device(folder, r92.read(root / "matched" / label / "identity.json"))
    dev.expect_boot = False
    threading.Thread(target=dev.reader, daemon=True).start()
    end = time.monotonic() + minutes * 60
    saved = None
    try:
        while time.monotonic() < end and saved is None and not dev.panic and not dev.unexplained:
            time.sleep(2)
            hit = dev.find(lambda r: r.get("event") == "dir_saved")
            saved = hit[0] if hit else None
    finally:
        dev.stop = True
        time.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()
    out = {"run": run_label, "saved": saved is not None, "panic": dev.panic, "unexplained_boot": bool(dev.unexplained)}
    if saved:
        sv = saved.get("saved") or {}
        out.update(save_heap=saved.get("save_heap"), ms=sv.get("ms"), readback_ms=sv.get("readback_ms"),
                   written=sv.get("written"), freed=sv.get("freed_bytes"), packed=sv.get("packed_bytes"),
                   ram=sv.get("ram_bytes"), copied=sv.get("copied_bytes"))
    r92.save(folder / "receipt.json", out)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
