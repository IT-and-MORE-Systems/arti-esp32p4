# #178: the nightly soak, and where it departs from #174's definition

Committed before the first night. "Clean" is [#174's definition](174-definition.md), word for word, with only the departures listed here. A later change is a new, dated section; nights already run are not judged again for a better figure.

Runner and reader: `experiments/arti-p4-desk/nightly.py`, on `soak174.py`, `series175.py`, `series176.py`, `sum174.py` and `board092.py`. No new console command, no new image.

## Departures

1. **Image:** r175f (app SHA-256 `91f023a02c4ce41fba1e8d186409a09c623470ba0b8fb75be67d18096a259340`), not r172e.
2. **A night, not one long run:** 23:00 to 07:00. No new cold start after 06:25, no new refresh after 06:35, no new cycle after 06:50; at 07:08 whatever still runs is ended. A case ended that way is INVALID.
3. **Case (c) of #176** (two new kinds, rules of [176-plan.md](176-plan.md) section 1c):
   - `prep`, a cold start under load whose save is forced at READY (`torsavenow`). It counts only if the save's row names microdescriptors left out; if none were missing, or the row is unreadable, it is INVALID.
   - `gap`, a start on that directory 150 to 161.5 minutes after its valid-after. It counts only if the row "is due for its replacement; what it lacks is not fetched any more" is there.
   - Tried once a night, first, until one `gap` has counted (CLEAN or NOT CLEAN); then never again. While the kept directory waits for its hour there is no cold start (it would erase the card), and the clock floor is held (`torfloorstay on`; it is never lowered).
   - `prep` is not a counted cold start. It is one of the hour's four.
4. **Connectors** (`warm`, `stop`, and the start that gives the card a whole directory again after `prep`) are judged with the same rules and not counted. For them, and for `prep` and `gap`, the stop limit is #174's (2 s without load, 3 s under it) and READY at most 600 s.
5. **A refused stored directory or compact file** makes the case NOT CLEAN but is not a board fault (series176.py's reader). A heap corruption text or a wipe that is not intact is.
6. **Holding the board:** on the second panic or unexpected reset, and on the first damaged heap or wipe (#174 waited for a second). The file `HELD` then stops every later night until it is removed by hand. A board that does not answer after a reset, and a boot loop, are held too.
7. **No exit open, no full refresh more than once an hour, at most 4 cold starts in any 60 minutes.** Refreshes Tor makes on its own are not counted in that.
8. **A trial** (a run started by hand with `--trial`) is listed in the summary and never counted in any total.

## Kept from #174 unchanged

READY within 10 minutes without BLOCKED or a retry; nothing refused or escaped; no panic or reset; the save complete; the stop within 2 s without load and 3 s under it; the last Guard state write ok; the same Guards after the start; the wipe whole; a refresh without a newer directory is NOT DUE; INVALID only for a fault of the tool, the cable or the PC (and the two `prep`/`gap` conditions above). Failed, invalid and not-due cases stay in the table and nothing is repeated to improve a figure.
