# Engineering Communication #082 — Protected onion circuits, persistent state and warm start

Repository: IT-and-MORE-Systems/arti-esp32p4
Worktree: C:\Projects\SimpleGo\arti-esp32p4-bootstrap
Branch: feat/tor-bootstrap, reviewed head ed3e557, draft PR #9
Read first: docs/engineering/081, 045, 039, 035 and
experiments/arti-p4-bootstrap/README.md.
Talk to Sascha in German. Repository material in English.

GOAL
The board starts Tor from flash with the same guards and a stored
directory, with the same protections a standard Arti client has.

AUTHORIZATION (given by Sascha by sending this)
- Public Tor network: up to 40 bootstraps on COM8 and 10 on the PC. Keep
  Arti's own retry and backoff logic.
- New partition table on COM8. Content outside nvs and phy_init may be
  overwritten, including the synthetic Guard fixture at 0x810000. Its
  private backup stays.
- #049 no longer has to be restored. Leave the last working Tor image.
- Not allowed: COM14, eFuses, Secure Boot, flash encryption, C6 firmware.

A. SAME PROTECTIONS AS STANDARD ARTI (do this first)
1. The build uses arti-client with default-features = false and without
   "vanguards". tor-guardmgr then compiles VanguardMode to Disabled only.
   Enable it. Prove in the image and in a run that onion circuits use
   vanguards-lite. Correct #081, which does not mention this.
2. Enable "compression" again (zstd and xz).
3. Compare all resolved features with the default arti 2.9.0 binary:
   security, path selection, padding, congestion control, CGO, memory
   quota, and the TLS ClientHello towards relays (ring offers no
   X25519MLKEM768). List each difference and whether a guard, relay or
   network observer can see it. Fix what is cheap, report the rest.

B. FLASH LAYOUT (32 MiB)
- factory 8 MiB at 0x10000, tor_state 256 KiB at 0x810000, and a new
  tor_dir area behind it with two slots for atomic directory updates.
- With the new space choose speed over size for hot code (SHA3, parsing,
  curve arithmetic). No task may block a core long enough to trigger the
  watchdog: yield or move the work, do not just raise the timeout.

C. GUARD STATE
- Connect the live GuardMgr and timeout state to the durable path from
  #035 to #045. New guards must be committed before they are used.
- The writer needs an internal stack and one owner for all flash access.
- Check the 16 KiB and 64 KiB limits against real data (about 10 KB so
  far) and raise them with reserve.
- Bound the write rate. Report writes per day and expected wear.
- A corrupt or unreadable state must fail closed with a clear error. It
  must never silently pick new guards.

D. DIRECTORY CACHE AND WARM START
- Store consensus, certificates and microdescriptors. On load, run Arti's
  normal validation: signatures, lifetime and digests. Cached data gets
  no extra trust.
- Interrupted write: the previous slot stays usable.
- Use consensus diffs for updates.
- Store a lower time bound (valid-after of the last good consensus) and
  reject an older clock. UTC still comes from the PC in this step.

E. LINK STATE
Tell Arti when the WLAN is down, so that it does not retry 76 times in
17 s. Reconnect promptly when the link is back.

F. ACCEPTANCE ON COM8
1. One cold start with empty flash, then five warm starts in a row. Same
   guards every time (compare hashes locally, publish only match or not).
2. Reset during a Guard write and during a directory write, three times
   each, then a correct start.
3. 20 onion connections to find the cause of the 100.6 s outlier in run 8.
   Keep the request rate low.
4. A run of at least 4 hours with one stream per 5 minutes, two WLAN
   losses and at least one consensus update. Streams must keep working
   during the update.
5. Peer-side capture at the PC's Ethernet port if it can see the board's
   traffic. Otherwise state that a leak test is still open.

G. REPORT #083, at most two pages
Times for cold and warm start, memory, stacks, image size, the feature
comparison, writes and wear, every failure and its fix.
Then a short section on running Tor on its own chip next to the Phone:
what it needs (flash, PSRAM, internal RAM, CPU), whether an ESP32-S31
with 32 MB PSRAM or a second ESP32-P4 fits, and what has to cross the
link to serve the frozen sg_transport API. Paper study only.

Change the base of PR #9 to main. Keep it a draft and do not merge.
Pushing to feat/tor-bootstrap is authorized, privacy check before every
push, conventional commits by module. Archive this as docs/engineering/082.
Send Sascha a short German note after A and after D, then continue.
Finish with a short German summary.

## Addendum 1 — One chip, no second ESP

Do not interrupt the F1 series or the PC hold run for this.

Direction from Sascha: Tor and the Messenger run together on the one
ESP32-P4. Drop the study of a separate Tor chip in section G.

Order: finish F1 and F2 with the current image. Then do points 2 and 3.
Run F3 to F5, above all the 4-hour run, with the resulting final image.
After an image change, repeat one cold and two warm starts and one reset
during each kind of write. The full F1 and F2 series is not needed again
unless you changed the state or directory code.

1. Replace section G in #083 with a budget for one ESP32-P4: flash, PSRAM
   and internal RAM for Tor next to the Phone firmware. Use the published
   SimpleGo branches read only. No COM14.

2. Internal RAM is now a design goal: at most 30 KB extra at the peak,
   compared with idle Wi-Fi. #080 measured 43 KB with the 5,760 byte TCP
   window and 61 to 85 KB with 32 KiB. Find what uses it: pbufs, socket
   mailboxes, task control blocks, small allocations, Hosted buffers, and
   the new flash owner. Move what is safe to PSRAM and compare TCP windows
   between both values. Report start time against RAM for each setting.
   If 30 KB cannot be reached, report the best value and what blocks it.

3. Flash: list what can leave the Tor image without weakening it. Start
   with SQLite, which is still linked (static-sqlite) although the RAM
   store replaced it. Give sizes for a fast build, a size-optimised build
   and a mix with only hot code optimised for speed.

4. Estimate the compressed size of the Tor image with xz, as used by
   Espressif's bootloader_support_plus. Do not change the bootloader.

The limit stays at 40 board bootstraps in total. If it gets tight, skip
window comparisons first, not the acceptance runs. Everything else in
#082 stays the same.

## Addendum 2 — Overnight soak after a warm start

Do not interrupt F4. Four board attempts are left after it.

F4 starts cold and therefore avoids the fragmentation case. A real device
nearly always starts warm. So when F4 and its evidence are saved:

1. Run F4b: the same 4-hour soak on the unchanged b6 image, started WARM
   from the stored state and directory. It must include at least one
   consensus update. One attempt, no retry, no code change before it.
2. Record before, during and after each update: free PSRAM, largest free
   block, allocation failures, whether the update succeeded, whether
   streams kept working. A failure is a valid result. Keep the full log.
3. Push the finished commits and the #083 draft before F4b starts, after
   the privacy check, so that the work is safe overnight.
4. Then finish #083 with F4 and F4b as separate results. State clearly
   that a cold-start pass does not cover the warm case.
5. Add to #083, from existing data and source only: where the 34.7 s of
   the warm start go, why both PC updates arrived as a full consensus
   although a diff was requested, and how the microdescriptor text can
   leave PSRAM after the flash export.

Do not start fixes. They come in #084 after the review.
