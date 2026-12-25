"""#168 (LAB ONLY): the board series for image r167a. The console, the install and the hold are series163.py's;
`torstopcase` is lab167.c's. Added here: waits on the raw capture from the last command on (`wait:R_NAME:S`; a row
another task's print cut is still found), `wait:R_quiet:S` (the running download brought no `dl_live` row for 8 s: the
apply runs) and `send:?torstart` (sent only if the last start by the mode switch returned -1).

  python -B series168.py PRIVATE PLAN RUN

Plans, in the series' order:
  p168     install with --hold, `comreset`, a warm start, `torupdatefull`, watched 10 minutes after it began
  r168     P's refresh once more to its end, then case R: `torupdatefull` stopped in its download, restart; stopped in its apply, restart
  lw168    a full refresh to its end, case L (five stop/wipe/start cycles), then W without the load
  sw168    case R again, then case S (forced saves under the #115 load, stopped in the slot part and in the compact part), then W under the load
  cb168    cases C and B in one boot under the #115 load: seven cold starts, stopped in dir_consensus, dir_certs,
           dir_microdescs and first_circuit; then three starts: stopped 90 s after READY, again 90 s after READY, and the
           last one with its save
W: the mode switch of the core (`transport direct`, simplego_tor_stop(400), then at once `transport tor`,
simplego_tor_start()), the documented way of a device. The Ethernet PHY is powered down for 40 s around it, so nothing
can leave the board while the mode is direct.
"""
import json
import re
import sys
import time
from pathlib import Path
import series163 as s

s.LABEL = "r167a"
FIG, STK = s.FIG, s.STK
NAMES = {
    "ready": rb'"event":"phase","phase":"ready"', "consensus": rb'"event":"phase","phase":"dir_consensus"', "certs": rb'"event":"phase","phase":"dir_certs"',
    "microdescs": rb'"event":"phase","phase":"dir_microdescs"', "circuit": rb'"event":"phase","phase":"first_circuit"', "updating": rb'"event":"phase","phase":"dir_update"',
    "case": rb'"event":"stop_case"', "saved": rb'"event":"dir_saved"', "slot": rb'"event":"save_slot_done"',
    "update": rb'"event":"update"', "tormode": rb'"event":"mode_changed","mode":[0-9],"rc":-?[0-9]+(?s:.*)"event":"mode_changed"',
}
STOP = ["send:torstopcase n 0 1 0", "wait:R_case:60", "sleep:2"]
START = ["send:torstart"]
# P again (its first forced request timed out at the caches; the lab switch covers one request): a refresh to its end.
FULL = [*FIG, "send:torupdatefull", "wait:R_updating:330", "wait:R_update:300", "sleep:50", *FIG]
W = ["send:linkloss 40", "sleep:3", "send:transport direct 10000", "send:transport tor 10000", "wait:R_tormode:40", "sleep:4",
     "send:?torstart", "wait:R_ready:400", "sleep:10", *FIG, "send:torstatus", "sleep:2"]

# R again (R168's first stop fell on READY, its second on the decode of the body): a stop 8 s after the refresh began (the body
# arrives), and one 47 s after it (whole-document refreshes: the body is decoded 37 to 40 s after the request, parsed at 54 to 58 s).
R2 = [x for d in (8, 47) for x in ("send:torupdatefull", "wait:R_updating:330", f"sleep:{d}", *STOP, *FIG, *START, "wait:R_ready:400", "sleep:15")]

s.PLANS = {
    "p168": (["comreset", "wait:R_ready:600", "sleep:15", *FIG, "send:torupdatefull", "wait:R_updating:330", "sleep:90", *FIG,
              "sleep:165", *FIG, "sleep:165", *FIG, "sleep:165", *FIG, *STK, "sleep:3"], 30, True),
    "r168": (["sleep:2", *FULL, "send:torupdatefull", "wait:R_updating:330", "sleep:10", *STOP, *FIG, *START, "wait:R_ready:400", "sleep:15",
              "send:torupdatefull", "wait:R_updating:330", "wait:R_quiet:200", "sleep:2", *STOP, *FIG, *START, "wait:R_ready:400",
              "sleep:15", *FIG, "sleep:3"], 40, False),
    "lw168": (["sleep:2", *FULL, *[x for _ in range(5) for x in ("send:torarenastop", "wait:R_ready:400", "sleep:10", *FIG)],
               *STK, *W, "sleep:3"], 32, False),
    "sw168": (["sleep:2", *R2, *s.LOAD_ON, "sleep:5", "send:torsavenow", "sleep:12", "send:torarenastop", "wait:R_ready:400",
               "sleep:15", *FIG, "send:torsavenow", "wait:R_slot:300", "sleep:1", "send:torarenastop", "wait:R_ready:400", "sleep:15",
               *FIG, *W, "send:dispload off", "sleep:10", *FIG, *STK, "sleep:3"], 46, False),
    "cb168": ([*s.CLEAR, *s.LOAD_ON, "send:torprio 255 255 0", "sleep:5",
               "send:torgo", "wait:R_consensus:300", "sleep:15", *STOP,
               *START, "wait:R_certs:500", "sleep:1", *STOP,
               *START, "wait:R_microdescs:500", "sleep:20", *STOP,
               *START, "wait:R_circuit:700", *STOP, *FIG,
               *START, "wait:R_ready:900", "sleep:90", "send:torarenastop", "wait:R_ready:900", "sleep:90",
               "send:torarenastop", "wait:R_ready:900", "wait:R_saved:900", "sleep:10", *FIG, *STK, "send:dispload off",
               "sleep:10", *FIG, "sleep:3"], 75, False),
}


def console():
    import console114
    import run092 as r92
    main0 = console114.main
    pred0 = console114.pred
    console114.pred = lambda ev: ev if ev.startswith("R_") else pred0(ev)

    def main():
        write, find = r92.Device.write, r92.Device.find
        quiet = {"n": 0, "t": 0.0}

        def raw(self):
            with open(self.out.name, "rb") as f:
                f.seek(getattr(self, "mark168", 0))
                return f.read()

        def write168(self, line):
            if line == "?torstart":
                last = re.findall(rb'"event":"mode_changed","mode":[0-9],"rc":(-?[0-9]+)', raw(self))[-1:]
                print(json.dumps({"mode_start_rc": last and int(last[0])}), flush=True)
                if last != [b"-1"]:
                    return
                line = "torstart"
            if line and line not in ("torarena", "mem", "torstk", "torstatus", "transport tor 10000", "torstart"):
                self.out.flush()
                self.mark168 = self.out.tell()
            elif line == "torstart":
                self.out.flush()
                self.mark168 = self.out.tell()
            write(self, line)

        def find168(self, p, since=0.0):
            if not isinstance(p, str):
                return find(self, p, since)
            self.out.flush()
            data = raw(self)
            if p == "R_quiet":
                n = data.count(b'"event":"dl_live"')
                if n != quiet["n"]:
                    quiet.update(n=n, t=time.monotonic())
                return [{"event": p}] if n and time.monotonic() - quiet["t"] >= 8 else []
            return [{"event": p}] if re.search(NAMES[p[2:]], data) else []

        r92.Device.write, r92.Device.find = write168, find168
        main0()

    console114.main = main
    s.console()


if __name__ == "__main__":
    if sys.argv[1] == "--console":
        console()
    else:
        s.__file__ = str(Path(__file__).resolve())
        sys.exit(s.main())
