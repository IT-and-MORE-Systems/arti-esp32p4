# Engineering Communication #094 results: core b329744 on the desk image, onion only

Assignment: [#094](094-desk-b329744.md). Numbers: `experiments/arti-p4-desk/evidence/runs-092.json`
(runs `c2o1`, `soako1`, field `pc_exit_probes_094`). Core `b329744`, read only.

## 1. Answers

| Question | Answer |
| --- | --- |
| Home relay reachable through exits (3 probes)? | **No.** Probe 1 at 21:35:14 (2026-12-10) got no TCP connection within 28 s (`probe094.py`, one exit connection). The result was decided, so probes 2 and 3 were not made: each would have been one more exit connection to a relay that drops them. Everything below ran **against our onion relay by its onion address only**. |
| C2 on b329744 (onion only) | **PASS.** Board joins CLI F (45.0 s), board invites and CLI G joins (the d2-r2 path, 26.3 s, first `/c` answered `sentConfirmation`). 4 of 4 exchanges, 8 of 8 board messages and 4 of 4 CLI messages exactly once. |
| C3 soak, 4 h, Ethernet (onion only) | **PASS.** 4 h 01 min, 48 of 48 exchanges (F and G alternate every 5 min). Board to CLI 52 of 52 once (with the 4 sent during the link loss), CLI to board 48 of 48 once, 0 duplicates, 0 marked failed. No panic, one boot (the runner's reset), no unexplained restart. |
| Exit path stalls during the runs? | **None possible, none seen.** The image's exit path was off from the build (`exitpath`: 0 tries in both runs); the PC's Tor ran with `OnionTrafficOnly`. The only exit connection to our relays in #094 was probe 1 (21:35:14, stalled). |
| C2 and C3 over exits (contacts A, B, the home relay by name) | **INCONCLUSIVE, not run**: the home relay drops handshakes from exits (row 1). |

## 2. The Phone chat's four checks (b329744)

| Check | c2o1 | soako1 |
| --- | --- | --- |
| Receipts per contact: board got (core `RCPT ... matched` lines) / CLI got | core lines F 3, G 2; by sequence number 5 of 8 board messages delivered: the 4 exchanges and 1 of the 4 sent during the link loss (the run ended 50 s after them; the runner now waits 120 s); CLI 4 of 4 | F 24 of 24 (26 lines), G 24 of 24 (26 lines); CLI 48 of 48; 0 receipts for an unknown message |
| 60 s receive watch: reconnects after "no answer" | 0 | 0. Two connection losses, neither from the watch: the link loss (read error at 6083 s, reconnect when the IP was back) and one read error on the relay stream at 7611 s (2 h 07 min), reconnect started after 0.4 s, onion stream open in 0.8 s, no message lost |
| `tt count` (direct, direct onion, tor, tor onion) | start 0/0/1/1, end 0/0/41/14 | start 0/0/1/1, end **0/0/301/54**: **direct 0** |
| Messages sent during a link loss (`linkloss 30`, PHY down) | IP back 35.0 s after the link went down; 2 to F and 2 to G sent while it was down: all **once and in order**, the last at the CLI 28.7 s (F) and 40.4 s (G) after the IP was back | same at 101 min: IP back after 35.0 s; 2+2 once and in order, last 32.4 s (F) and 42.7 s (G) after the IP |

Tor opens that were not onion (247 in the soak, 27 in c2o1) were refused locally by
the closed exit path (`ERR_UNREACHABLE`, no network traffic): the core retried every
60 s the 4 messages that c2b1 (#093) left in contact A's outbox. They still wait.

## 3. Connection budget

`rust/arti.rs` counts every exit try: at most 6 per 10 min, refused locally above;
two failed tries in a row of at least 8 s each turn the exit path off without a
further try. Console `exitpath`, `exitpath on|off`; `-ExitOff` builds it off. Over
#094: board 0 exit tries, PC 1 (probe 1), most in any 10 min: 1.

## 4. Run table

| Run | Image | Tor ready | Clock set (warm) | lwIP TCP / targets | Updates and re-estimate |
| --- | --- | --- | --- | --- | --- |
| c2o1 (attempt 15) | d5o | 42.7 s | 12.8 s, 3 Guards, 0 fallbacks, spread 130 ms, waited 0 ms | 12 to 3 relays, all in consensus; 0 DNS, 0 UDP other, 5 DHCP | none (25 min) |
| soako1 (attempt 16) | d5o | 42.9 s | 12.9 s, 3 Guards, 0 fallbacks, spread 127 ms, waited 0 ms | 22 to 3 relays, all in consensus; 0 DNS, 0 UDP other, 5 DHCP | 3 diffs (58.6 s, 22.9 s, 22.5 s), parsed on a blocking task (11.8, 9.0, 9.0 s), watcher late at most 325 ms during the parse; re-estimate at 3 h 01 min accepted, 3 relays, correction 0 ms, spread 1 ms |

Connects per start: 3 at clock set, at ready and at ready + 120 s in both runs.
Message times in the soak: board to CLI median 8.5 s (max 19.0 s), CLI to board median
3.2 s (max 5.6 s). Clock error against the PC (its clock is stepped by Windows Time):
-187 ms at set, between -574 and -186 ms over the soak.

## 5. Memory

| | c2o1 | soako1 |
| --- | --- | --- |
| PSRAM free, lowest | 11.65 MB | 10.34 MB |
| Largest PSRAM block, lowest | 9.18 MB | 5.77 MB (#093 soak: 6.2 MB) |
| Tor heap, peak | 13.65 MB | 14.80 MB |
| Core and rest (PSRAM above idle minus Tor), max | 2.23 MB | 2.55 MB |
| Internal RAM above idle, max | 87 KB | 84 KB |
| Allocation failures | 0 | 0 |

## 6. Findings and corrections

- **#093 receipt finding was a runner defect.** The core's delivery event carries the
  sequence number only (contact index always 0); `run092.py` matched it by slot, so only
  slot 0 found its rows. By sequence number soak 1 had 18 of 18 board receipts from B.
  Runner fixed; dated note added to #093. For the Phone chat: `SG_EVT_DELIVERY_STATUS`
  has no contact index in `b329744` (`smp_notify_ui_delivery_status`), core unchanged.
- **Onion only re-homes the board in RAM.** The image's test relay (private fragment,
  RAM only, not saved) is the onion relay, so the soak used new contacts F and G; the
  stored home relay and contacts A, B, D are unchanged. In such a build the core
  ignores `ERR AUTH` for the old queues (their subscriptions fail after a reconnect).

## 7. Images, flash and budget

- **d5o** (onion relay, exit path off from build): app `c6aad285…`, elf `b4469083…`, 5,260,464 B.
- **d5** (same code, home relay by name): built, not installed.
- **Flash:** `run092.py install` only: partition table and app. Every check passed (chip, 32 MiB, `nvs_keep`, `phy_init`, core NVS unchanged). No erase, `tor_state` and `tor_dir` kept.
- **Not changed:** no eFuse, Secure Boot or flash encryption change; COM14 not opened; transport API v1 unchanged.
- **Budget:** 3 board bootstraps in #094 (install, c2o1, soako1), 16 of 30 used, 14 left.

## 8. Open

C2 over exits (contact A) and the soak with contacts A and B on the home relay by
name, once the home relay accepts handshakes from exits again (checked by one probe at
a time). The 4 messages waiting for A since c2b1.
