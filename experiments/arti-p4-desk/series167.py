"""#167 (LAB ONLY): the board series for image r167a (a stop is seen everywhere). The console, the
install and the hold are series163.py's; the plans are new. Stops are made by the console command
`torstopcase P MS NET RESTART` (device/main/lab167.c): the Phone's stop (sgtor_start_cancel) at a
set moment, simplego_tor_stopped polled, network changes during the stop, after it and beside the
wipe (NET 1), the wipe and its check.

  python -B series167.py PRIVATE PLAN RUN

Plans:
  first167   install with --hold, `comreset`; the first start stopped 1 s into dir_stored (case b);
             the stored directory (past valid-until) copied from the card to tor_dir (`sdtodir`)
  save       no board step here: board092.py dirsave (tor_dir to PRIVATE), the board stays held
  b167       case b without the load: `comreset` (its start stopped after 3 s), 6 s, 10 s
  bload167   case b under the #115 load: 1, 3, 6, 10 s
  a167       cases a: three starts on the expired directory, the link taken down in software in
             dir_stored, the stop 20 s after the bootstrap is done; the third with the link back
             40 s after the stop, watched 70 s
  cold167    case d: a cold start with its save, a full refresh, a warm start in the same boot
"""
import sys
from pathlib import Path
import series163 as s

s.LABEL = "r167a"
FIG, STK = s.FIG, s.STK
CASE = lambda t, more=(): [f"send:torstopcase s {t} 1 0", "wait:stop_case:120", *more, "sleep:3"]
START = ["send:torstart"]


def held(link_s, before=20, watch=()):
    """A start whose link goes down while the stored directory is read; the stop `before` s after the bootstrap."""
    return [*START, "wait:phase=dir_stored:60", f"send:linkloss {link_s}", "wait:bootstrapped:120", f"sleep:{before}",
            "send:torstopcase n 0 1 0", "wait:stop_case:60", *watch]


s.PLANS = {
    "first167": (["comreset", "sleep:4.5", *CASE(1000), "send:sdls", "sleep:5", *FIG, "send:sdtodir", "sleep:150", "sleep:3"], 8, True),
    "b167": (["comreset", "sleep:4.5", *CASE(3000), *START, *CASE(6000), *START, *CASE(10000), *FIG, "send:sdls", "sleep:5"], 8, False),
    "bload167": ([*s.LOAD_ON, "sleep:5", *[x for t in (1000, 3000, 6000, 10000) for x in (*START, *CASE(t))], *FIG,
                  "send:dispload off", "sleep:3", "send:sdls", "sleep:5"], 12, False),
    "a167": ([*held(90, watch=["sleep:75"]), *held(90, watch=["sleep:75"]), *held(100, watch=["sleep:115"]), *FIG,
              "send:sdls", "sleep:5"], 18, False),
    "cold167": ([*s.CLEAR, "send:torprio 255 255 0", "sleep:5", "send:torgo", *s.END, "send:torupdatefull", "sleep:200", *FIG,
                 *s.RS(0), *STK, "sleep:3"], 38, False),
}

if __name__ == "__main__":
    # the console child is series163.py --console (it takes label and steps from the command line)
    s.__file__ = str(Path(s.HERE) / "series163.py")
    sys.exit(s.main())
