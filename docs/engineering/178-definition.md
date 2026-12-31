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

## 2026-12-29 (#179), from the night of 2026-12-29 on

What "clean" means does not change. The night of 2026-12-28 stays as it was judged.

1. **A start's own rows.** READY, the relay's connection and the first open count only from rows after the new start's own row (`tor_start`). After a stop was asked for, the old session still prints for about a second, the phase "ready" among them. In case 69 of the first night the runner took such a row for the new start's and ended the case at `dir_stored`. The case stays NOT CLEAN, with that cause noted in `summary.md`.
2. **Waiting time is used.** While nothing of a block can be done (its refresh is not yet due, or the next cold start not yet allowed), the runner runs an extra cold start if the minute of the hour is below 18 and the limit of 4 cold starts in any 60 minutes (10 minutes apart) allows it, else an extra stop/wipe/start cycle with the block's load and streams. Minute 18 and later is left to cycles, so that a cold start does not fetch the directory the refresh waits for. These are ordinary `cold` and `cycle` cases and count like the others. A block that lacks only its refresh ends after 80 minutes without it.
3. **Case (c) of #176 is out of the nights** (departure 3 above no longer applies; its reader stays for the logs that have the two kinds). Reasons, from the source and the logs:
   - The forced save does not wait for missing microdescriptors: only a save that is not forced does (at most 300 s, `warm::save_due`).
   - `left_out`, on which the runner judged `prep`, counts texts the save refused, not microdescriptors that are missing. The saved directory did lack 1,000 (second trial) and 500 (first night); nothing was missing in the first trial.
   - But the save's compact copy is written after the directory itself, about 40 s later, from the directory then in use, which is complete by then. With one region a slot loads only with its compact copy, so the next start reads the complete set and `gap` can never be due for what it lacks. A stop between the two writes leaves a slot that is not loaded at all.
   - No console command of r175f holds back the microdescriptor download. A next lab image needs one, say `tormdhold`: after READY no further microdescriptors are fetched until released, so that both the slot and its compact copy are written incomplete.

## 2026-12-30 (#180), from the night of 2026-12-30 on

What "clean" means does not change.

1. **A row that cannot be used is skipped and counted.** Two tasks that print into each other can leave text that still parses, with a value of another shape (night 2026-12-29, case 86: a list had become a string). Such a row is left out of the reading.
2. **Such a row never makes a case clean.** A case that would be CLEAN or NOT DUE is INVALID if a `phase` or `tor_failed` row of it could not be read, or a row of another kind that the verdict reads with no later readable one of that kind, or if it has no `region` row at all.
3. **An error of the runner or its reader in one case** makes that case INVALID; Tor is stopped and wiped and the night goes on. The third such case in a row ends the night. HELD is as before.
4. **Cold starts.** Whenever the limits allow one (4 in any 60 minutes, 10 minutes apart), a cold start goes before a filler cycle, except at minute 18 to 45 of an hour whose refresh the block still waits for. This replaces "below minute 18" of point 2 of 2026-12-29. In the simulation a night has 24 cold starts.
5. **Case 86 of the night 2026-12-29** is entered as INVALID, a fault of the runner. No other figure of that night changed.

## 2026-12-31 (#182), from the night of 2026-12-31 on

1. **A refused wipe is asked again.** `simplego_tor_region_wipe()` answers `ESP_ERR_INVALID_STATE` (259) while something of Tor still runs, for example a call of the device into Tor. Then nothing was wiped and nothing checked, and all figures of the row are 0, `intact` too. The runner asks again for up to 3 s. Every refusal is counted in the night's table and in `summary.md`.
2. **What counts as a fault.** A wipe that ran and did not find the heap intact holds the board (HELD), as before. A wipe still refused after 3 s makes the case NOT CLEAN with the reason and does not hold the board. A case whose wipe was refused and then ran well is CLEAN.
3. **Image r175f** names no reason in its row and has no `torstopped`; its wipe looks at the same things itself, so the runner only repeats it. In a `cycle` the device wipes by itself and starts again at once: there r175f has no second try, and a refusal makes the case NOT CLEAN. From the next lab image on the device repeats it itself.
4. **Case 55 of the night 2026-12-30** stays NOT CLEAN. Its wipe was refused after 0 ms with no thread of Tor alive; the region's figures before and after are ordinary. It was no damaged heap, although the runner said so and held the board.
