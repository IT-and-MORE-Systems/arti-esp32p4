# Engineering Communication #092: One firmware for the desk messenger: Ethernet, own clock, Tor and the core

Archived as received. Results: [#093](093-desk-headless-results.md).

Talk to Sascha in German. Code, docs and commits in English. No em dashes.

Worktree: C:\Projects\SimpleGo\arti-esp32p4-bootstrap
Repository: IT-and-MORE-Systems/arti-esp32p4
New branch: feat/desk-headless from 9561e50
Lab: a new lab folder on D:. Board: Waveshare on COM8 only, Ethernet as the
uplink. Never open COM14.
Read first: docs/engineering/091-trusted-time-results.md and
docs/engineering/087-smp-over-tor-results.md. Archive this text as
docs/engineering/092-desk-headless.md. Report is #093.

REVIEW OF #091 (accepted)
- Clock rule, bounds and attack tests checked. Add as a dated note to
  #091: the 51 s wait in d1-warm2 is a defect, not the window rule. After
  d1-warm1 fetched a fresh consensus at bootstrap, the floor rose to its
  valid-after but the snapshot in flash kept the old consensus. Do not
  shorten the report.

GOAL
One headless firmware for the Waveshare board: Ethernet, own clock, Tor and
the SimpleGo core. After power on it runs without the PC, reconnects its
contacts over Tor and exchanges messages.

A. FIXES FROM #091
1. Floor and snapshot: the floor never rises above the valid-after of the
   consensus stored in flash. Save the snapshot after every new consensus,
   at bootstrap too. Proof: two warm starts in a row; the second is ready
   without waiting for a fresh consensus while the stored one is still
   inside its validity.
2. Fewer probe connections: on a warm start take the clock samples from
   the channels to the persisted Guards that Arti opens anyway, and add
   fallback directories only up to the minimum of three. Cold start stays
   as in #091. Report connections per start against stock arti 2.9.0
   warm and cold on the PC.
3. Re-estimate the clock every 3 hours from the NETINFO of channels Arti
   already has, same rule as at start. Small corrections are slewed, never
   a jump back below the floor. Disagreement keeps the current clock and is
   logged.
4. Move the consensus parse off the executor onto a blocking task, as the
   diff in #090.

B. ONE IMAGE
Combine the device apps of #086 (core and Tor transport), #088 (Ethernet,
Wi-Fi off) and #090 (clock) into one experiment
experiments/arti-p4-desk. Headless, status lines on UART, existing serial
test commands for invitations and messages. No PC time and no PC
provisioning at runtime. Wi-Fi credentials are not needed and not built in.

Core: SimpleGo repository, read only, never changed or pushed.
- If the Phone chat has posted branch and commit of its core fixes
  (fix/phone-18t-core, see claude/board/phone.md or a new
  claude/phone-tor-comm file), pin that commit.
- Otherwise pin 5232f3f as in #086 and say so. Then a message loss
  caused by the known core finding 2 is recorded as such, not as a Tor
  failure.

C. BOARD RUNS (live Tor, Ethernet)
At most 30 board bootstraps, at least 60 s apart. Stop and analyse after
two failures with the same cause.
C1. Power cycle: the runner asks Sascha in German to unplug the USB cable
    for 10 s and plug it back in (at most twice in total). After power on:
    clock without PC, Tor ready, contacts reconnected, messages both ways.
    Report the time from power on to the first message delivered.
C2. Messages both ways through an onion SMP relay (CLI through the Tor
    Expert Bundle as in #086 D2) and through an exit.
C3. Soak 4 hours from a warm start: a message every 5 minutes in each
    direction, one cable pull, at least two directory updates, one clock
    re-estimation. Pass: every message arrives exactly once (or the loss
    is the known core finding 2 on 5232f3f), no abort, no unexplained
    restart.
For every run report: Tor heap, core memory, lowest free PSRAM and
largest block, internal RAM above idle, connects (relays only, 0 DNS,
0 UDP besides DHCP).

LIMITS
- No weakening of Tor: path rules, Guards, vanguards-lite, padding and
  all checks stay as in Arti. No fallback to direct, ever.
- No eFuse, Secure Boot or flash encryption changes.
- Normal app flash, no full chip erase. Keep nvs, phy_init and the core's
  NVS partition. tor_state and tor_dir may be erased for cold runs.
- No MAC addresses, IP addresses, DHCP values, relay keys, invitation
  links, message text, Guard data or raw captures in the repository or in
  chat.
- Preserve failed results. Fix forward, no reverts.

GIT
Conventional Commits, split by module. Privacy check before every push.
Pushing feat/desk-headless is approved. Do not merge anything and do not
touch main. A draft PR to main is fine.

REPORT
docs/engineering/093-desk-headless-results.md, two pages at most. Start
with: does the board run Tor and the messenger from power on without the
PC, and did every message of the soak arrive exactly once, yes or no. Then
the fixes, the run table, memory, what is open, the core commit used, and
the flash method. End with a short German summary here.

## Addendum 1 (2026-12-10): merge PR #12 into main

Sascha approved this on 2026-12-10 at 11:43. This approval covers PR #12
only, once.

1. Check that PR #12 still points at 9561e50 and main at 4a1b1b4. If
   anything moved, stop and report what changed.
2. Mark PR #12 ready for review and merge it into main with a merge commit
   (no squash, no rebase). Do not delete feat/tor-time.
3. Confirm the new main commit with git ls-remote and report it.
4. feat/desk-headless stays based on 9561e50, which is in main after the
   merge; nothing has to be rebased. Nothing else may touch main during
   #092.

Done on 2026-12-10: PR #12 pointed at 9561e50 and main at 4a1b1b4; merged
with a merge commit, main is now 386a45b (parents 4a1b1b4 and 9561e50);
feat/tor-time kept.

## Addendum 2 (2026-12-10): use the fixed core b329744

The Phone chat answered #009: claude/phone-tor-comm-010.md. Read it.

1. Pin the SimpleGo core to fix/phone-18t-core at
   b3297442058128c0450dc95918b78b3e0bf7f21b (read only, as before). It is
   based on 253c711, not on 5232f3f: compare the public headers and
   sg_platform_t with 5232f3f and adapt only our lab device app. Never
   change the core. If the core needs something our board cannot give,
   stop and describe it.
2. Runs already made on 5232f3f stay in the report as they are.
3. Repeat on b329744: C2 (onion relay and exit, including the d2-r2 path
   where the CLI joins through the board's invitation) and the C3 soak.
4. Report what the Phone chat asks for: receipts per contact (joined and
   invited), every reconnect after the 60 s receive watch with the time
   since the first unanswered command, opens by onion name and direct
   (tt count; direct must stay 0), and whether a message sent during a
   link loss arrives once and in order.
5. Link losses in these runs are simulated in software (Ethernet PHY down
   for 30 s). Sascha's ports are PoE, so do not ask him for any more
   cable or power pulls in #092.
