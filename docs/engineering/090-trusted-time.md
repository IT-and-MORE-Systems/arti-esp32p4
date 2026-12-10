# Engineering Communication #090: Trusted time without the PC

Archived as received. Results: [#091](091-trusted-time-results.md).

Talk to Sascha in German. Code, docs and commits in English. No em dashes.

Worktree: C:\Projects\SimpleGo\arti-esp32p4-bootstrap
Repository: IT-and-MORE-Systems/arti-esp32p4
New branch: feat/tor-time from c0c8975
Lab: a new lab folder on D:. Board: Waveshare on COM8 only, Ethernet as the
only uplink as in #088. Never open COM14.
Read first: docs/engineering/089-dir-updates-header-ethernet-results.md.
Archive this text as docs/engineering/090-trusted-time.md. Report is #091.

REVIEW OF #089 (accepted)
- Checked against the commits. The streamed diff, the dropped TAP key
  (Arti's main microdescriptor parser does the same) and the shrunk
  vectors do not weaken any check.
- Add a dated note to #089: the board's chip is ESP32-P4 revision v1.3.
  Do not shorten the report.

GOAL
The board gets a trustworthy wall clock without the PC and without any
clearnet time service, and Tor starts with it, warm and cold.

A. DESIGN FIRST (short note in the report, then build)
1. Find out what Arti 2.9.0 already offers: clock skew from NETINFO
   cells (tor-proto ClockSkew), skew estimates in the guard manager and
   directory manager, and how certificate and consensus lifetime checks
   behave when the local clock is wrong.
2. Sources allowed: the clock floor in flash (newest valid-after seen),
   the NETINFO time of authenticated relays (fallback directories with
   built-in identities, Guards, other relays), the lifetime of a
   consensus whose signatures verified, and the P4's RTC across a reset
   while power stayed on.
3. Never use SNTP, NTP, HTTP Date of clearnet hosts or the PC's time for
   the board's clock. The PC's time may only serve as the reference to
   measure the error, recorded by the runner, never sent to the board.
4. Rule to build: the clock never goes below the floor; an estimate needs
   at least three distinct authenticated relays and uses the median; it
   must fall inside the validity window of a verified consensus once one
   is available; otherwise Tor stays not ready (fail closed) and the
   status says why. Keep a monotonic clock separate from the wall clock.
5. Do not switch off certificate or consensus time checks. If the cold
   path needs a time before it can verify anything, use the floor and
   Arti's own skew handling, and explain exactly how a lying relay is
   bounded.

B. BUILD
On the PC twin first, then on the board. The board app no longer takes
UTC from the PC in normal runs. A lab switch may still inject a wrong
start time for tests.

C. TESTS (PC twin)
1. One relay lies by plus 6 hours, another by minus 6 hours: the median
   stays within 30 s of the reference.
2. All sources too few or inconsistent: Tor stays not ready, no stream.
3. A replayed old consensus with a valid signature does not move the
   clock back below the floor.

D. BOARD RUNS (live Tor, Ethernet)
At most 30 board bootstraps, at least 60 s apart. Stop and analyse after
two failures with the same cause.
D1. Warm start with no time from the PC: error against the reference, time
    to ready, exit and onion stream.
D2. Cold start (empty state and directory) with no time from the PC.
D3. Start with a lab start time 1 day in the past and 1 day in the future:
    the board corrects itself or stays fail closed, never uses the wrong
    time for a stream.
D4. Soft reset while powered: time kept through the RTC, checked again.
D5. Soak: 2 hours from a warm start without PC time, a stream every 5
    minutes, at least one directory update. Record the clock error every
    10 minutes.

E. SMALL ITEMS
1. zstd room: reserve 8 times the compressed size first, the
   ZSTD_decompressBound only when zstd asks for more.
2. Move the diff application (12.4 s) off the executor thread onto a
   blocking task. Show that streams and the watcher stay on time.

LIMITS
- No weakening of Tor: path rules, Guards, vanguards-lite, padding and
  all checks stay as in Arti.
- No eFuse, Secure Boot or flash encryption changes.
- Normal app flash, no full chip erase. Keep nvs, phy_init and the core's
  NVS partition. tor_state and tor_dir may be erased for cold runs.
- No MAC addresses, IP addresses, DHCP values, relay keys, Guard data or
  raw captures in the repository or in chat.
- No changes to SimpleGo repositories.
- Preserve failed results. Fix forward, no reverts.

GIT
Conventional Commits, split by module. Privacy check before every push.
Pushing feat/tor-time is approved. Do not merge anything and do not touch
main. A draft PR to main is fine.

REPORT
docs/engineering/091-trusted-time-results.md, two pages at most. Start
with: does the board start Tor with a trustworthy clock without the PC,
warm and cold, yes or no. Then the design in short, the error table, the
attack tests, what is open, and the flash method used. End with a short
German summary here.
