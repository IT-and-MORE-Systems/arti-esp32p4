# #176: the night run on r175f, the plan

Fixed on 2026-12-26 before the first case. It is not changed afterwards. Runner and reader: `experiments/arti-p4-desk/series176.py`; the drawn moments: `moments176.json` beside it.

- **Image:** r175f exactly as it was in #175 (app SHA-256 `91f023a02c4ce41fba1e8d186409a09c623470ba0b8fb75be67d18096a259340`), installed with `--hold` after the identity check. No build, no change to Tor or to the archive candidate.
- **Time:** no new case after 07:25 (stops that are left: 07:40); at 07:50 Tor is stopped whatever runs. The end is before 08:00: Tor stopped and wiped, load off, the board idle.
- **The load** of #115 is on in every case but the first boot. No exit opens.

## 1. The cases, in this order of importance

**a) Case 9 of r175e on purpose, 3 times** (`limit`). A cold start, a full refresh asked for right after READY; the start's save takes longer (about 425 s after READY today) than the refresh waits for it (300 s).

- **It counts only if the rows show it:** `start_work_released` names a wait of 300 s or more that ended at the limit (its third number has grown), the start's save ended after that moment, a consensus body came afterwards, and a newer directory went into use. Without a newer one at the caches: NOT DUE. Anything else missing: INVALID. Both are made again.
- **Clean:** point 2 of the decision; the decoder's live memory during the refresh at most 700,000 B (its own 512 KiB cache holds 0.61 MB; with the start's 2 MiB cache it was 1.1 to 2.1 MB); the newer directory saved within 20 minutes; the stop within 3 s.
- They begin between minute 3.5 and 6.5 of an hour. Read from 64 cold starts of #174 and #175: asked before minute 8, every cache still gave the hour before's directory; from about minute 20 on nearly all have the new one, and the refresh asks at about minute 19.
- At most 6 cold starts in the whole run, one full refresh an hour. Nothing else runs before the first of them.

**b) 60 stops under load, no more and no fewer.** 40 with the relay online (`online`: a start, the relay online, 6 s, the stop) and 20 at a drawn moment of a start (`moment`: 0 to 160 s after it; a loaded start needs about that long until the relay is online).

- Order and moments were drawn once and are in `moments176.json`. All 60 are made with the same command (`torcancelat 0`), the one of 21 of today's 26.
- INVALID and made again: no row of the stop, no start before it, the relay not online (`online` only), a command without its answer. A late stop is never invalid. For a stop later than 2 s its steps are kept.
- The stops of all other cases are reported apart and do not count here.

**c) A directory that lacks microdescriptors when its replacement is due** (`prep`, `gap`): possible without a new image. In 23 of #174's 29 cold starts under load, READY came with 1,000 and more still missing.

- After a) is done: one cold start whose save is forced at READY (`torsavenow`), so that the stored directory is incomplete. It is kept; a second start gives the card a whole one again, so that b) does not begin with it.
- 150 to 161.5 minutes after its valid-after a start loads it. It counts if the row "is due for its replacement; what it lacks is not fetched any more" is there; clean if in addition the refresh began only after the first connection stood (or the hold's limit), without a broken handshake. Not due yet: INVALID, made again while the time allows.

**d) If time is left:** starts with the hold and a refresh due at once (`start`), as in #175.

A stored directory of 135 minutes and more is renewed by such a start, or, from 160 minutes on, by a plain one (`warm`, not counted).

## 2. The decision, as assigned

1. **Stops under load:** the 26 of #175 on r175f (23 within 2 s) and these 60 together. At least 78 of 86 within 2 s, none later than 3 s.
2. **In every case,** also in those that do not count: nothing refused, nothing escaped, region peak below 8,000,000 B, no panic, no BLOCKED, the last state write good, the Guards the same, the wipe whole, leak counters 0.
3. **All 3 cases of a)** reached and clean.

Today's and tonight's stops are also reported separately. Invalid cases stay in the table.

## 3. Faults

- A refused block: the log of that case is saved on its own, the run goes on.
- A second panic, unexpected reset, damaged heap or wipe: the board is held in its ROM loader and the run ends.
- The clock floor stays where it is during the run (`torfloorstay on`), so that the kept directories can be used; it is never lowered.
