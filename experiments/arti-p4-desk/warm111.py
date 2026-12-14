"""#111: one warm start of the desk board from a stored directory that is hours
old, at a start ceiling. Run it right after a bootloader hold.

The ceiling exists only as the console line `torfit` of the running app, which
restarts it once. So there are two warm boots: the reset (or the reset when the
port opens), then torfit's restart. torfit is sent only if, when the console is
up, the first boot cannot have asked for a consensus or microdescriptors (no
directory loaded, clock not set, no bootstrap row). Otherwise the first boot is
measured as it is, "no ceiling". After torfit, the second boot counts only if
its stored directory is still old; else the run is INCONCLUSIVE.

  python -B warm111.py PRIVATE LABEL RUN

The UART capture stays in PRIVATE/runs/RUN; the summary prints sizes and times.
"""
import argparse
import json
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cold109  # noqa: E402
import run092 as r92  # noqa: E402

r92.LIMIT = 94  # #111: 2 warm boots (ledger at 92 when #111 started)
CEILING_KB, MARGIN_KB = 16894, 6144  # as #110
AFTER_READY_S = 20 * 60
OLD_S = 3 * 3600  # the stored consensus: at least 3 periods old
CONSOLE_S = 15    # a console later than this after the reset: "cannot tell"
UPDATE_KEEP = ("kind", "bytes", "requests", "usable", "failed_downloads", "start_ms", "dur_ms", "psram_free_before",
               "largest_before", "min_before", "lowest_sampled", "min_after", "free_after", "largest_after",
               "alloc_failed", "heap_before", "window_peak", "heap_after")
# Rows that exist only once Arti's client may have asked for documents.
DIR_EVENTS = ("dir_loaded", "clock_set", "clock_ready", "bootstrap", "bootstrapped", "tor_ready", "update", "dir_saved")


def stamp():
    return time.strftime("%H:%M:%SZ", time.gmtime())


def wait(dev, pred, timeout, since=0.0):
    end = time.monotonic() + timeout
    while not dev.panic and not dev.unexplained:
        hit = dev.find(pred, since)
        if hit:
            return hit[0]
        if time.monotonic() >= end:
            break
        time.sleep(0.05)
    return None


def ev(name):
    return lambda r: r.get("event") == name


def asked_directory(dev, before=float("inf")):
    rows = dev.find(lambda r: r["_t"] < before and (
        r.get("event") in DIR_EVENTS
        or (r.get("event") == "phase" and str(r.get("phase", "")).startswith("dir_"))))
    return sorted({r["event"] for r in rows})


def book(root, label):
    """A ledger entry without the 60 s spacing: torfit's restart must come at once."""
    data = r92.read(root / "attempts.json")
    r92.require(len(data["board"]) < r92.LIMIT, "board bootstrap budget exhausted")
    data["board"].append({"t": time.time(), "label": label})
    r92.save(root / "attempts.json", data)


def stored(dev, since):
    """The stored consensus this boot loaded: its valid-after and its age now."""
    row = wait(dev, ev("dir_loaded"), 60, since)
    va = ((row or {}).get("loaded") or {}).get("newest_va")
    return {"valid_after": va, "age_s": round(time.time() - va) if va else None}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("label")
    p.add_argument("run")
    a = p.parse_args()
    r92.require(r92.read(a.root / "installed.json")["matched"] == a.label, "image not installed")
    folder = a.root / "runs" / a.run
    folder.mkdir(parents=True)
    out = {"run": a.run, "opened": stamp()}
    dev = r92.Device(folder, r92.read(a.root / "matched" / a.label / "identity.json"))
    threading.Thread(target=dev.reader, daemon=True).start()
    try:
        # Boot 1: the reset of the port open, or our own hard reset.
        end = time.monotonic() + 8
        while time.monotonic() < end and not dev.boots:
            time.sleep(0.05)
        out["port_open_reset"] = bool(dev.boots)
        if out["port_open_reset"]:
            r92.reserve(a.root, f"{a.run}-boot1-port-open (warm)")
        else:
            r92.reserve(a.root, f"{a.run}-boot1-reset (warm)")
            dev.reset()
        out["boot1"] = stamp()
        console = wait(dev, ev("core_run"), CONSOLE_S)
        asked = asked_directory(dev)
        out["boot1_console_seen"], out["boot1_directory_rows"] = bool(console), asked
        t0, path = 0.0, "no ceiling"
        if console and not asked:
            first = dev.now()
            dev.expect_boot = True
            dev.write("")  # ends a stray byte in the line buffer (t111w lost its torfit to one)
            time.sleep(0.5)
            dev.write(f"torfit warm {CEILING_KB} {MARGIN_KB}")
            out["torfit_sent"] = stamp()
            book(a.root, f"{a.run}-boot2-torfit (warm)")
            if wait(dev, ev("cold_dir_restart"), 30, first):
                path = "torfit"
                fit = wait(dev, ev("fit"), 60, first)
                out["boot2"] = stamp()
                if not fit:
                    out["error"] = "boot 2: no fit row"
                    return
                t0 = fit["_t"]
                boot2 = dev.boots[-1]["s"] if len(dev.boots) > 1 else t0
                out["boot1_directory_rows_before_restart"] = asked_directory(dev, boot2)
            else:
                out["torfit_ignored"] = True  # not sent again: boot 1 is measured
                dev.expect_boot = False
        out["path"], out["t0"] = path, t0
        out["stored_directory"] = stored(dev, t0)
        age = out["stored_directory"]["age_s"]
        out["stored_old"] = age is not None and age >= OLD_S
        if path == "torfit" and not out["stored_old"]:
            out["verdict"] = "INCONCLUSIVE: the stored directory is not old"
        ready = wait(dev, ev("tor_ready"), 20 * 60, t0)
        out["ready"] = stamp() if ready else None
        if not ready:
            out["error"] = "no Tor ready"
            return
        deadline = time.monotonic() + AFTER_READY_S
        upd = wait(dev, lambda r: r.get("event") == "update" and (r.get("requests") or 0) > 0, AFTER_READY_S, t0)
        out["refresh_seen"] = stamp() if upd else None
        if upd:
            # The first save of the new directory (within 10 min), then one more memory sample.
            wait(dev, ev("dir_saved"), max(0, deadline - time.monotonic()), t0)
            time.sleep(35)
        dev.write("mem")
        time.sleep(3)
    finally:
        dev.stop = True
        time.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()
        out["panic"] = dev.panic
        out["unexplained_boot"] = bool(dev.unexplained)
        out["boot_count"] = len(dev.boots)
        out["reset_reasons"] = [b["reset_reason"] for b in dev.boots]
        out["closed"] = stamp()
        since = out.get("t0")
        if since is not None:
            out["start"] = cold109.summary(folder)
            out["updates"] = [{k: r.get(k) for k in UPDATE_KEEP} | {"s": round(r["_t"] - since, 1)}
                              | {"stages": [[s.get("stage"), s.get("heap"), s.get("peak_before"), s.get("ms")]
                                            for s in ((r.get("detail") or {}).get("stages") or [])]}
                              for r in dev.find(ev("update"), since) if (r.get("requests") or 0) > 0]
            out["mem_rows"] = [{"s": round(r["_t"] - since, 1), "tag": r.get("tag"), "psram": r.get("psram"),
                                "tor_heap": r.get("tor_heap")} for r in dev.find(ev("mem"), since)]
        r92.save(folder / "receipt.json", out)
        print(json.dumps(out))


if __name__ == "__main__":
    main()
