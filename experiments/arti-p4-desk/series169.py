"""#169 (LAB ONLY): the board series for image r169a (stops under full load within 2 s). Console, install, hold and raw
waits are series168.py's; `torstopat WHERE N SAVE RESTART` and `torstopoff BITS` are lab169.c's.

  python -B series169.py PRIVATE PLAN RUN

Plans, in the series' order:
  c169   install with --hold, `comreset`, the card store cleared, then cold starts in one boot. Under the #115 load from the start on:
         stops in dir_consensus, dir_certs (3, and one with the freeing of ended threads switched off), dir_microdescs (3). Then three
         cold starts with the load on from READY, stopped in the first save's snapshot part, and a last one with its save
  m169   on the running board, a cold start under way: the three dir_microdescs stops of c169; no start after the last
  q169   m169 continued with the sampler on (its second stop was already armed)
  d169   install with --hold, `comreset` with nothing stored (the boot itself is a cold start): under the load a stop in dir_certs and one in a microdescriptor parse, then
         two cold starts stopped in the first save's snapshot part and a last one with its save
  w169   the same boot, warm: under the load READY, first_circuit (3), relay_connect (3), dir_stored; the stored directory is read before
         the load comes on (14 s after the start)
  v169   forced saves under the load, stopped in the slot part (3) and in the compact part (3; the load comes on 9 s into the save)
  g169   install with --hold, `comreset`, warm: w169 without its last stop
  n169   without load: three stop/wipe/start cycles, then `torupdatefull` with its save
  x169   the card store cleared, one more cold start, its first save stopped while the snapshot is collected
  f169   four stops in first_circuit on the running board
"""
import sys
from pathlib import Path
import series168 as s8

s = s8.s
import os
s.LABEL = os.environ.get("SG169", "r169b")
FIG, STK = s.FIG, s.STK
s8.NAMES["at"] = rb'"event":"stop_at"|"event":"stop_at_missed"'
READY = ["wait:R_ready:900", "sleep:12"]


def at(where, n=0, save=0, again=1, limit=600):
    return [f"send:torstopat {where} {n} {save} {again}", f"wait:R_at:{limit}", "sleep:4"]


ON, OFF = "send:dispload on 3000 15000", "send:dispload off"


def quick(where, n=0, before=14):
    """The restart after the last stop reads the stored directory without the load; the load is on well before the stop."""
    return ["sleep:3", OFF, "sleep:1", f"send:torstopat {where} {n} 0 1", f"sleep:{max(before - 4, 1)}", ON, "wait:R_at:600", "sleep:3"]


def saved(where, n, before=0):
    """A forced save stopped at `where`: the start without the load, the load on before the save (or `before` s into it)."""
    if not before:
        return [ON, "sleep:8", f"send:torstopat {where} {n} 1 1", "wait:R_at:600", OFF, "wait:R_ready:900", "sleep:12"]
    return [f"send:torstopat {where} {n} 1 1", f"sleep:{before}", ON, "wait:R_at:600", OFF, "wait:R_ready:900", "sleep:12"]


def first_save(where, n):
    """A cold start without the load to READY, the load on, the first save stopped at `where`."""
    return ["sleep:3", f"send:torstopat {where} {n} 0 1", "wait:R_ready:900", ON, "wait:R_at:900", OFF, "sleep:2"]


s.PLANS = {
    "f169": (["sleep:2", "send:torstopprof 1", *[x for _ in range(4) for x in at("first_circuit")], "sleep:2"], 20, False),
    "c169": (["comreset", "wait:R_ready:600", "sleep:5", *s.CLEAR, *s.LOAD_ON, "send:torprio 255 255 0", "send:torstopprof 1", "sleep:5", "send:torgo",
              *at("dir_consensus", 15000, limit=900),
              *[x for n in (300, 1000, 2500) for x in at("dir_certs", n, limit=900)],
              "send:torstopoff 2", *at("dir_certs", 1000, limit=900), "send:torstopoff 0",
              *[x for n in (5000, 20000) for x in at("dir_microdescs", n, limit=900)],
              *at("@md_parse", 1500, limit=900), OFF, *FIG,
              *first_save("@snap_collect", 2), *first_save("@snap_sort", 10), *first_save("@snap_sort", 60),
              "wait:R_ready:900", "wait:R_saved:900", "sleep:5", *FIG, *STK], 80, True),
    "m169": (["sleep:1", "send:torstopoff 0", *at("dir_microdescs", 5000, limit=900), *at("dir_microdescs", 20000, limit=900),
              *at("@md_parse", 1500, again=0, limit=900), *FIG], 30, False),
    "q169": (["sleep:2", "send:torstopprof 1", "wait:R_at:900", "sleep:4", *at("@md_parse", 1500, again=0, limit=900), *FIG], 30, False),
    "d169": (["comreset", "sleep:2", *s.LOAD_ON, "send:torprio 255 255 0", "sleep:1", "send:torstopprof 1", "sleep:1", *at("dir_certs", 300, limit=900), *at("@md_parse", 1500, limit=900), OFF, *FIG,
              *first_save("@snap_sort", 10), *first_save("@snap_collect", 2),
              "wait:R_ready:900", "wait:R_saved:900", "sleep:5", *FIG, *STK], 80, True),
    "w169": (["sleep:2", "send:cpusample on", "send:torstopprof 1", ON, "sleep:6", *at("ready"),
              *[x for _ in range(3) for x in quick("first_circuit")],
              *[x for n in (0, 500, 1500) for x in quick("relay_connect", n)],
              *quick("dir_stored", 6000, 1), OFF, "wait:R_ready:900", "sleep:8", *FIG], 60, False),
    "v169": (["sleep:2", "send:cpusample on", OFF, "sleep:3",
              *saved("@slot_cons", 3), *saved("@slot", 500), *saved("@slot", 5000),
              *saved("@compact", 2, 9), *saved("@compact", 60, 9), *saved("@compact_read", 1, 9), *FIG, *STK, "sleep:3"], 60, False),
    "x169": (["sleep:2", OFF, *s.CLEAR, "sleep:3", "send:torgo", *first_save("@snap_collect", 2)[1:-1], "sleep:4", *FIG], 30, False),
    "g169": (["comreset", "wait:R_ready:300", "sleep:6", "send:cpusample on", "send:torstopprof 1", "sleep:1", ON, "sleep:6", *at("ready"),
              *[x for _ in range(3) for x in quick("first_circuit")],
              *[x for n in (0, 500, 1500) for x in quick("relay_connect", n)],
              OFF, "wait:R_ready:900", "sleep:8", *FIG, *STK], 60, True),
    "n169": (["sleep:2", OFF, "sleep:5", *FIG,
              *[x for _ in range(3) for x in ("send:torarenastop", "wait:R_ready:400", "sleep:8", *FIG)],
              "send:torupdatefull", "wait:R_updating:330", "wait:R_update:300", "wait:R_saved:400", "sleep:5", *FIG, *STK,
              "send:torstatus", "sleep:3"], 30, False),
}

if __name__ == "__main__":
    if sys.argv[1] == "--console":
        s8.console()
    else:
        s.__file__ = str(Path(__file__).resolve())
        sys.exit(s.main())
