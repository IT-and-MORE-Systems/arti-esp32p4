"""#110: listen to the running desk board (no reset, no bootstrap) until its
directory watcher reports a consensus update (an `update` row with at least
one request; the start's own load window has none) or MINUTES
pass. With --nudge-after S, `torupdate` is sent once S seconds after the
listening started if no update was reported by then (Arti's own schedule first).
The UART capture stays in PRIVATE/runs/RUN; the summary prints sizes and times.

  python -B attach110.py PRIVATE LABEL RUN MINUTES [--nudge-after S]
"""
import argparse
import json
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run092 as r92  # noqa: E402

KEEP = ("kind", "bytes", "requests", "usable", "failed_downloads", "start_ms", "dur_ms", "psram_free_before",
        "largest_before", "min_before", "lowest_sampled", "min_after", "free_after", "largest_after",
        "alloc_failed", "heap_before", "window_peak", "heap_after")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("label")
    p.add_argument("run")
    p.add_argument("minutes", type=float)
    p.add_argument("--nudge-after", type=float)
    a = p.parse_args()
    r92.require(r92.read(a.root / "installed.json")["matched"] == a.label, "image not installed")
    folder = a.root / "runs" / a.run
    folder.mkdir(parents=True)
    dev = r92.Device(folder, r92.read(a.root / "matched" / a.label / "identity.json"))
    dev.expect_boot = False
    threading.Thread(target=dev.reader, daemon=True).start()
    t0 = time.monotonic()
    end = t0 + a.minutes * 60
    nudged = None
    upd = None
    try:
        while time.monotonic() < end and upd is None and not dev.panic and not dev.unexplained:
            time.sleep(2)
            if a.nudge_after is not None and nudged is None and time.monotonic() - t0 >= a.nudge_after:
                dev.write("")
                time.sleep(0.5)
                dev.write("torupdate")
                nudged = round(time.monotonic() - t0, 1)
            # An update window with a request (the start's own load window has none).
            hit = dev.find(lambda r: r.get("event") == "update" and (r.get("requests") or 0) > 0)
            upd = hit[-1] if hit else None
    finally:
        dev.stop = True
        time.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()
    out = {"run": a.run, "update_seen": upd is not None, "nudged_after_s": nudged, "panic": dev.panic,
           "unexplained_boot": bool(dev.unexplained)}
    if upd:
        out.update({k: upd.get(k) for k in KEEP})
        det = upd.get("detail") or {}
        st = det.get("stages") if isinstance(det, dict) else None
        if st:
            out["stages"] = [[s.get("stage"), s.get("heap"), s.get("peak_before"), s.get("ms")] for s in st]
    r92.save(folder / "receipt.json", out)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
