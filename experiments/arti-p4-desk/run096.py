"""#096 COM8 runner (LAB ONLY): phase timing of simplego_tor_status.h.

  time LABEL RUN KIND   one start, until the phase READY (the messenger's relay
                        online) and 60 s more; the board's phase history
                        ("torphases") and two status rows ("torstatus")
  table RUN...          the timing table of the receipts (markdown)

KIND
  install  the boot after `run092.py install` (booked there): no reset, the
           runner attaches at once; the history covers the seconds it missed
  warm     hard reset (booked here)
  cold     console "torcolddir": Tor stops (the Guard state is flushed), the
           board restarts once in software with the stored directory ignored
           (it stays in flash; tor_state and tor_dir are not touched) and the
           RTC not kept, as after power on (booked here)

Stage and install with run092.py; the bootstrap ledger is PRIVATE/attempts.json
(at most 30, 60 s apart). The UART capture stays in PRIVATE/runs/RUN; the
receipt holds phase names, times since boot and counts only.
"""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run092 as r92  # noqa: E402

ORDER = ["net_link", "net_dhcp", "off", "guards_load", "clock", "guards_connect", "dir_stored", "dir_consensus",
         "dir_certs", "dir_microdescs", "first_circuit", "relay_connect", "ready"]


async def history(dev, t1):
    """The phase history and one status row. An empty line first: a stray
    byte after the port opens would spoil the command (t96w1)."""
    for _ in range(3):
        dev.write("")
        await asyncio.sleep(0.5)
        dev.write("torphases")
        await asyncio.sleep(2)
        if dev.find(lambda r: r.get("event") == "phases", t1):
            break
    dev.write("torstatus")
    await asyncio.sleep(2)


async def fetch(root, label, run_label, folder):
    """No reset, no bootstrap: the history of the running board (its times are
    since its boot), added to an existing receipt."""
    ids = r92.read(root / "matched" / label / "identity.json")
    dev = r92.Device(folder, ids)
    dev.expect_boot = False
    threading.Thread(target=dev.reader, daemon=True).start()
    try:
        t1 = dev.now()
        await history(dev, t1)
        hist = dev.find(lambda r: r.get("event") == "phases", t1)
        st = dev.find(lambda r: r.get("event") == "torstatus", t1)
        return (hist[-1] if hist else None), [{k: v for k, v in s.items() if not k.startswith("_")} for s in st]
    finally:
        dev.stop = True
        await asyncio.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()


async def one_start(root, label, run_label, kind, folder):
    ids = r92.read(root / "matched" / label / "identity.json")
    dev = r92.Device(folder, ids)
    threading.Thread(target=dev.reader, daemon=True).start()
    rec = {"label": label, "run": run_label, "kind": kind, "started": time.strftime("%Y-%m-%d %H:%M")}
    try:
        # sdgo: the held start of the installed image; #112 phoneinstall: the boot
        # after installing an image built with -PhoneHeapKB (it may end BLOCKED).
        if kind in ("install", "sdgo", "phoneinstall"):
            rec["attempt"] = "booked by install"
        else:
            rec["attempt"] = r92.reserve(root, run_label)
        t0 = dev.now()
        if kind == "warm":
            dev.reset()
        elif kind == "cold":
            dev.expect_boot = True
            dev.write("torcolddir")
        elif kind in ("fitwarm", "fitcold"):
            # #106: a restart with the Phone's PSRAM for Tor (MB[0] KB) and that ceiling.
            dev.expect_boot = True
            dev.write(f"torfit {'cold' if kind == 'fitcold' else 'warm'} {MB[0]} {MARGIN[0]}")
        elif kind in ("phonewarm", "phonecold"):
            # #112: a restart with the Phone's fragmented PSRAM and the start ceiling MB[0] KB.
            dev.expect_boot = True
            dev.write(f"torphone {'cold' if kind == 'phonecold' else 'warm'} {MB[0]}")
        elif kind == "sdgo":
            # #104: the held start goes on with the directory slots on the card.
            dev.expect_boot = False
            dev.write("torgo sd")
        elif kind == "storesd":
            # #103: a restart with the directory slots on the SD card.
            dev.expect_boot = True
            dev.write("torstoresd")
        elif kind in ("ceilwarm", "ceilcold"):
            # #103: a restart with a start ceiling for Tor's heap (MB).
            dev.expect_boot = True
            dev.write(f"torceil {'cold' if kind == 'ceilcold' else 'warm'} {MB[0]}")
        elif kind == "staletest":
            # #100: a cold restart in which Arti refuses every consensus as stale.
            dev.expect_boot = True
            dev.write("torstaletest")
        elif kind == "probefail":
            # #100: a warm restart whose clock probe counts the first Guard as failed.
            dev.expect_boot = True
            dev.write("torprobefail")
        # #103: a start under a ceiling may end BLOCKED instead (the ceiling crossed).
        ends = ("ready", "blocked") if kind.startswith(("ceil", "fit", "phone")) else ("ready",)
        ready = await dev.wait(lambda r: r.get("_p") == "SG96" and r.get("event") == "phase" and r.get("phase") in ends, 15 * 60, t0)
        rec["ended_in"] = ready.get("phase") if ready else None
        rec["ready_seen"] = ready is not None
        if ready is None:
            rec["error"] = "no READY phase within 15 min"
        await asyncio.sleep(60 if ready else 1)
        t1 = dev.now()
        await history(dev, t1)
        hist = dev.find(lambda r: r.get("event") == "phases", t1)
        rec["phases"] = hist[-1]["rows"] if hist else None
        rec["history_full"] = hist[-1].get("full") if hist else None
        st = dev.find(lambda r: r.get("event") == "torstatus", t1)
        rec["torstatus"] = [{k: v for k, v in s.items() if not k.startswith("_")} for s in st]
        rtc = dev.find(lambda r: r.get("event") == "rtc", t0)
        rec["rtc"] = {k: rtc[-1].get(k) for k in ("reset_reason", "kept", "cold_dir")} if rtc else None
        dl = dev.find(lambda r: r.get("event") == "dir_loaded", t0)
        rec["dir_loaded"] = ({"slot": (dl[-1].get("loaded") or {}).get("slot") is not None, "ignored": dl[-1].get("ignored"),
                              "discarded": dl[-1].get("discarded")} if dl else None)
        tr = dev.find(lambda r: r.get("event") == "tor_ready", t0)
        rec["tor_ready"] = {k: tr[-1].get(k) for k in ("warm", "since_start_ms", "bootstrap_ms")} if tr else None
        cs = dev.find(lambda r: r.get("event") == "clock_set", t0)
        rec["clock_set"] = {k: cs[-1].get(k) for k in ("warm", "probe_ms", "since_start_ms", "guard_sources",
                                                        "fallback_sources")} if cs else None
        rec["live_phases"] = [[r.get("phase"), r.get("ms")] for r in dev.find(lambda r: r.get("_p") == "SG96" and r.get("event") == "phase", t0)]
        rec["panic"] = dev.panic
        rec["unexplained_restart"] = dev.unexplained
    finally:
        dev.stop = True
        await asyncio.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()
    return rec


def time_cmd(root, label, run_label, kind):
    r92.require(r92.read(root / "installed.json")["matched"] == label, "image not installed")
    folder = root / "runs" / run_label
    folder.mkdir(parents=True)
    rec = asyncio.run(one_start(root, label, run_label, kind, folder))
    rec["uart_sha256"] = r92.sha((folder / "device.uart").read_bytes())
    r92.save(folder / "receipt.json", rec)
    print(json.dumps({k: rec.get(k) for k in ("run", "kind", "attempt", "ready_seen", "error", "panic", "rtc", "dir_loaded")}))
    print(json.dumps(rec.get("phases")))


async def ask(root, label, folder, lines, events, wait_s):
    """#097: console lines to the running board (no reset, no bootstrap); the
    rows of `events` that answer them."""
    ids = r92.read(root / "matched" / label / "identity.json")
    dev = r92.Device(folder, ids)
    dev.expect_boot = False
    threading.Thread(target=dev.reader, daemon=True).start()
    try:
        t1 = dev.now()
        for line in lines:
            dev.write("")
            await asyncio.sleep(0.5)
            dev.write(line)
            await asyncio.sleep(1)
        await dev.wait(lambda r: r.get("event") == events[-1] and r.get("tag") == "asked", wait_s, t1)
        await asyncio.sleep(1)
        return [{k: v for k, v in r.items() if not k.startswith("_")} for r in dev.find(lambda r: r.get("event") in events, t1)]
    finally:
        dev.stop = True
        await asyncio.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()


async def card(root, label, folder, line, last, wait_s):
    """#104: one console line to the running board; its SG104 rows, until the
    row `last` accepts (no reset, no bootstrap)."""
    ids = r92.read(root / "matched" / label / "identity.json")
    dev = r92.Device(folder, ids)
    dev.expect_boot = False
    threading.Thread(target=dev.reader, daemon=True).start()
    try:
        t1 = dev.now()
        dev.write("")
        await asyncio.sleep(0.5)
        dev.write(line)
        await dev.wait(lambda r: r.get("_p") == "SG104" and last(r), wait_s, t1)
        await asyncio.sleep(3)
        return [{k: v for k, v in r.items() if not k.startswith("_")} for r in dev.find(lambda r: r.get("_p") == "SG104", t1)]
    finally:
        dev.stop = True
        await asyncio.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()


def card_cmd(root, label, run_label, line):
    folder = root / "runs" / run_label
    folder.mkdir(parents=True, exist_ok=True)
    sub = folder / f"{line}{len(list(folder.glob(line + '*')))}"
    sub.mkdir()
    last = {"sdinfo": lambda r: r.get("event") == "sdinfo_1bit" or r.get("mounted") is True,
            "sdformat": lambda r: r.get("event") == "sdformat_mount" or (r.get("event") == "sdformat" and (r.get("card_rc") or r.get("fatfs_rc"))),
            "sdspeed": lambda r: r.get("event") == "sdspeed",
            "sdseed": lambda r: r.get("event") == "sdslot" and r.get("slot") == 1,
            "sdls": lambda r: r.get("event") == "sdslot" and r.get("slot") == 1}[line]
    rows = asyncio.run(card(root, label, sub, line, last, 900))
    print(json.dumps(rows))


def ask_cmd(root, label, run_label, lines):
    folder = root / "runs" / run_label
    n = len(list(folder.glob("ask*")))
    sub = folder / f"ask{n}"
    sub.mkdir()
    rows = asyncio.run(ask(root, label, sub, lines, ["prof", "hw"], 120))
    rec = r92.read(folder / "receipt.json")
    rec.setdefault("asked", []).extend(rows)
    r92.save(folder / "receipt.json", rec)
    print(json.dumps([{k: r.get(k) for k in ("event", "tag", "kat_pass", "kat_fail", "kat_skipped", "sha_on", "sha_min", "rsa_on")} for r in rows]))


async def listen(root, label, folder, lines, secs):
    """#112: console lines to the running board (no reset), then listen SECS
    seconds; the capture stays in FOLDER."""
    ids = r92.read(root / "matched" / label / "identity.json")
    dev = r92.Device(folder, ids)
    dev.expect_boot = False
    threading.Thread(target=dev.reader, daemon=True).start()
    try:
        t1 = dev.now()
        for line in lines:
            dev.write("")
            await asyncio.sleep(0.5)
            dev.write(line)
            await asyncio.sleep(1.5)
        await asyncio.sleep(secs)
        keep = ("yield", "idle_gaps", "stacks", "stderr_failing", "stderr_probe", "stderr_test", "torrestart", "phone_heap_released",
                "phase", "tor_ready", "tor_failed", "start_ceiling_exceeded", "tor_thread_end", "tor_stopping", "torstart")
        await asyncio.sleep(0.3)
        dev.out.flush()
        # Parsed from the capture itself (every row prefix).
        import cold109
        rows = [r for _, r in cold109.rows(folder / "device.uart") if r.get("event") in keep]
        return rows, dev.panic, dev.unexplained
    finally:
        dev.stop = True
        await asyncio.sleep(0.3)
        if dev.port:
            dev.port.close()
        dev.out.close()


def listen_cmd(root, label, run_label, lines, secs):
    folder = root / "runs" / run_label
    n = len(list(folder.glob("listen*")))
    sub = folder / f"listen{n}"
    sub.mkdir(parents=True)
    rows, panic, unexplained = asyncio.run(listen(root, label, sub, lines, secs))
    r92.save(sub / "rows.json", {"lines": lines, "rows": rows, "panic": panic, "unexplained_restart": unexplained})
    for r in rows:
        if r.get("event") == "stacks":
            r = {"event": "stacks", "tor": [t for t in r.get("tasks", []) if str(t[0]).startswith(("tor", "dir", "md", "sha", "pthread"))]}
        print(json.dumps(r)[:400])
    print(json.dumps({"panic": panic, "unexplained_restart": unexplained, "capture": str(sub.name)}))


MB = [0]
MARGIN = [1536]


def fetch_cmd(root, label, run_label):
    folder = root / "runs" / run_label
    n = len(list(folder.glob("device*.uart")))
    sub = folder / f"fetch{n}"
    sub.mkdir()
    hist, st = asyncio.run(fetch(root, label, run_label, sub))
    rec = r92.read(folder / "receipt.json")
    if hist:
        rec["phases"] = hist["rows"]
        rec["history_full"] = hist.get("full")
        rec["phases_fetched_later"] = True
    rec.setdefault("torstatus_later", []).extend(st)
    r92.save(folder / "receipt.json", rec)
    print(json.dumps(rec.get("phases")))


def firsts(rows):
    """Seconds since boot at which each phase was first entered."""
    out = {}
    for name, ms, _pct, _blocked in rows or []:
        out.setdefault(name, ms / 1000)
    return out


def table_cmd(root, runs):
    recs = [r92.read(root / "runs" / r / "receipt.json") for r in runs]
    # Without the board's history (t96w1), the live rows; before the fix that
    # kept only SG96 rows, live rows could hold the app's own "phase" rows (numbers).
    cols = [firsts(r.get("phases") or [[p, ms, None, 0] for p, ms in r.get("live_phases", [])
                                        if isinstance(p, str) and ms is not None]) for r in recs]
    names = [n for n in ORDER if any(n in c for c in cols)] + sorted({n for c in cols for n in c} - set(ORDER))
    print("| phase | " + " | ".join(f"{r['kind']} {r['run']}" for r in recs) + " |")
    print("|---|" + "---|" * len(recs))
    for n in names:
        print(f"| {n} | " + " | ".join(f"{c[n]:.1f}" if n in c else "-" for c in cols) + " |")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root", type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("time")
    s.add_argument("label")
    s.add_argument("run_label")
    s.add_argument("kind", choices=["install", "warm", "cold", "probefail", "staletest", "storesd", "ceilwarm", "ceilcold", "sdgo", "fitwarm", "fitcold", "phonewarm", "phonecold", "phoneinstall"])
    s.add_argument("--mb", type=int, default=0, help="#103: the start ceiling for ceilwarm and ceilcold (MB)")
    s.add_argument("--margin", type=int, default=1536, help="#107: KB kept free beyond the ceiling in a fit run")
    s = sub.add_parser("fetch", help="the history of the running board (no reset) into RUN's receipt")
    s.add_argument("label")
    s.add_argument("run_label")
    s = sub.add_parser("card", help="#104: sdinfo, sdformat, sdspeed, sdseed or sdls on the running board")
    s.add_argument("label")
    s.add_argument("run_label")
    s.add_argument("line", choices=["sdinfo", "sdformat", "sdspeed", "sdseed", "sdls"])
    s = sub.add_parser("ask", help="#097: console lines to the running board (no reset); hw and prof rows into RUN's receipt")
    s.add_argument("label")
    s.add_argument("run_label")
    s.add_argument("lines", nargs="+")
    s = sub.add_parser("listen", help="#112: console lines to the running board (no reset), then listen")
    s.add_argument("label")
    s.add_argument("run_label")
    s.add_argument("secs", type=int)
    s.add_argument("lines", nargs="*")
    s = sub.add_parser("table")
    s.add_argument("runs", nargs="+")
    a = p.parse_args()
    if a.cmd == "time":
        MB[0] = a.mb
        MARGIN[0] = a.margin
        time_cmd(a.root, a.label, a.run_label, a.kind)
    elif a.cmd == "fetch":
        fetch_cmd(a.root, a.label, a.run_label)
    elif a.cmd == "card":
        card_cmd(a.root, a.label, a.run_label, a.line)
    elif a.cmd == "listen":
        listen_cmd(a.root, a.label, a.run_label, a.lines, a.secs)
    elif a.cmd == "ask":
        ask_cmd(a.root, a.label, a.run_label, a.lines)
    else:
        table_cmd(a.root, a.runs)


if __name__ == "__main__":
    main()
