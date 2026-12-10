# Engineering Communication #093: One firmware for the desk messenger

**Does the board run Tor and the messenger from power on without the PC? YES.** One image (`experiments/arti-p4-desk`): Ethernet, Wi-Fi not linked, the clock from Tor, the SimpleGo core. After a power cycle (c1b) the clock was set from three Guards after about 10 s, Tor was ready after 40 s, and the message CLI A had sent while the board was off was delivered **64 s after power on**; the board's first message reached the CLI after 92 s; then A and B both ways, all once.

**Did every message of the soak arrive exactly once? NO.** Soak 1 (core `5232f3f`, 4.1 h): no duplicate, no panic, no unexplained restart; CLI to board 37 of 37 once; board to CLI 31 of 37. All six losses are the known core finding 2 (the core marked the message failed when three exits in a row could not reach the home relay). From minute 150 the home relay `smp.simplego.dev` refused connections from Tor exits, not from the PC (section 4). The repeat on the fixed core `b329744` (addendum 2) hit the same block and was stopped after two failures with the same cause; C2 and C3 on `b329744` are still to be done.

## 1. Fixes of #091

| Fix | Result on the board |
|---|---|
| A1 floor and snapshot | The stored floor now rises only with the snapshot that holds the consensus; every newer consensus is saved, the one fetched at bootstrap too. w1 fetched a new consensus at bootstrap and saved it after 135 s (floor with it); **w2 was ready without waiting (0 ms)**, as were all later warm starts. |
| A2 probe connections | Warm: the samples come from the channels to the stored primary Guards, opened by Arti's own channel manager before the clock is set (runtime clock: the floor) and kept for Arti. **Every warm start: 3 Guards, 0 fallbacks, 3 TCP connects at clock set, at ready and 120 s later** (probe 1.0 s). #091: 7 to 9 per warm run. Stock Arti 2.9.0 on the PC: warm 0 at bootstrapped, 2 after 120 s (2 runs); cold 4 and 5, then 6 and 9. Cold start unchanged (#091 d2-cold1: 12). |
| A3 re-estimate | `tor-chanmgr` records each verified channel's `ClockSkew` with its wall clock. After 3 h (soak 1): **accepted, 5 relays from Arti's channels (3 open, 5 opened since start), correction 0 ms**: all within Arti's 2 s dead zone. Larger corrections slew at 500 ppm, never below the floor; more than 30 s, disagreement or too few relays keep the clock (tests `clock092.rs`, 8 of 8). |
| A4 parse off the executor | A downloaded consensus is parsed on a blocking task. Soak 1: diffs 9.0 and 8.9 s, parse 9.2 s on blocking tasks; the 1 s watcher was at most 155 ms late during the parse and 259 ms in the update window (#091: parse 12 s on the executor). The consensus loaded from flash at start is still parsed inline. |

## 2. Runs (live Tor, Ethernet; 13 of 30 board bootstraps booked, 12 of them booted)

| Run | Core | What | Ready | Messages (both ways once) | Exit timeouts | Result |
|---|---|---|---|---|---|---|
| w1 | 5232f3f | warm start | 42.5 s | 1 of 1 | 7 | PASS; consensus of the bootstrap saved |
| w2 | 5232f3f | warm start (A1) | 42.3 s, waited 0 ms | board to CLI lost (finding 2) | 6 | PASS for A1 |
| c2a | 5232f3f | C2: exit A, onion D (the board joined D; D's relay by onion name only) | 42.4 s | D 2 of 2 by onion; A: CLI to board 1 of 1, board to CLI lost (finding 2) | 5 | onion PASS, exit one way |
| c1b | 5232f3f | C1 power cycle | 40 s after power on | 3 of 3 each way; first in 64 s, first out 92 s | 0 | **PASS** |
| soak1 | 5232f3f | C3, 4.1 h, A and B, cable pull at 100 min (link back after 73 s) | 42.5 s | 31 of 37 out, 37 of 37 in, 0 duplicates | 88 | **FAIL**: 6 finding 2 losses, home relay blocked for Tor from 150 min |
| c2b1 | b329744 | C2 with the d2-r2 path, link loss in software | 36.3 s, clock from 3 Guards | none: the home relay was not reached (0 of 15 opens); the 4 board messages waited in the outbox (PENDING), none failed; `tt count`: direct 0, tor 1 | 44 | **FAIL**, stopped after 57 min: home relay blocked for Tor (see 4) |

C1a: Sascha's first pull came after the runner had given up waiting (one hour); that power cycle is counted, not captured. Every run: lwIP counted TCP connects to relays in the consensus only, **0 DNS, 0 UDP besides DHCP**, 0 other targets (soak 1: 28 connects to 5 relays). Clock error against the runner's PC clock: +0.37 to −0.32 s in the short runs; soak 1 −0.08 s at set, then −19 ppm. The PC stepped its own clock by +1.04 s at 16:54 (Windows time service), which shows as −1.1 s in the soak; the references carry about ±1 s.

## 3. Memory (all runs; `b329744` within the same bounds)

Lowest free PSRAM 10.3 MB, lowest largest block 6.2 MB, Tor heap peak 15.0 MB, core and rest (PSRAM above Ethernet idle minus Tor heap) 2.1 to 2.5 MB, internal RAM above idle at most 105 KB (minimum free 200 KB), 0 failed allocations. That is 4.7 MB more free PSRAM than the lowest of #087 (Wi-Fi, the #086 directory code).

## 4. Open

- **Home relay blocks Tor exits.** From about 17:32 the board's main connection failed at every try; C tor on the PC through the Tor Expert Bundle reached `smp.simplego.dev:5223` 0 of 9 times (up to 129 s each), the second relay 3 of 3, and the PC directly 3 of 3 in under 0.2 s. Before that, about two of three exits already timed out on it (C tor needed 10 to 35 s per connect at 14:00). Proposal: Sascha checks the server's firewall or rate limit for Tor exit addresses; then repeat C2 and C3 on `b329744`.
- **b329744 not yet measured.** Its first boot migrated the core's state into the key store (`sg_profile_boot`, profile open), loaded the three contacts and took the Tor clock (TOR_VERIFIED, PLAUSIBLE). In c2b1 messages to an unreachable relay waited in the outbox instead of failing. Still to report on it: receipts per contact, the 60 s receive watch, `tt count` (direct must stay 0), a message during a link loss.
- **Receipts of contact B** (the board joined B): 0 of 18 at the board in soak 1 on `5232f3f`, while the CLI got 14 of 18 for the other direction; the core matched receipts by message id only (fixed in `b329744`, `1bd190c`).
- **Re-estimate resolution.** Arti reports skews under 2 s as none, so drift below 2 s is not corrected (about 1 s per 14 h at −20 ppm).
- `claude/phone-tor-comm-010.md` was not found on this machine; addendum 2 and the Phone chat's report `phone-18t-report.md` in the core worktree were used.

## 5. Core and flash

Core: SimpleGo `5232f3f` for images d1 to d3 (no core fix was posted when #092 started), `b329744` (`fix/phone-18t-core`, addendum 2) for d4; read only, never changed or pushed. The app adapts to `b329744` (`sg_profile_boot`, `sg_mem`, Arti registered again after the test transport). `run092.py install` (`board092.py`, esptool 5.7.0) writes only the partition table (0x8000) and the app (0x10000); every step checks chip (ESP32-P4 v1.3), private base MAC, 32 MiB flash, `nvs_keep` and `phy_init` against the backup, and that the step left the core's NVS unchanged. Private backups of the core's NVS before #092 and before `b329744`. `tor_state` and `tor_dir` were not erased. No eFuse, Secure Boot or flash encryption change; COM14 never opened.

## Note (2026-12-10, from #094)

The finding "Receipts of contact B: 0 of 18 at the board in soak 1" is wrong; it was a
defect of the runner, not of the core. The core's delivery event carries the message's
sequence number only (its contact index is always 0), and `run092.py` looked for the
row with the contact's slot, so only contact A (slot 0) ever found its receipt. Counted
by sequence number in the private capture of soak 1, the board got receipts for
**18 of 18** messages to B and 13 of 19 to A (the other 6 to A are the messages the
core marked failed, finding 2). The runner is fixed in #094; the text above is kept.
