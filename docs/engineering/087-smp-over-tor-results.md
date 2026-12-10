# Engineering Communication #087: SimpleX over Tor on the board

**Messages over Tor both ways: YES.** The unchanged SimpleGo core (`5232f3f`) on the Waveshare board, in `TOR_STRICT` with the Arti transport, exchanged messages with delivery receipts in both directions with SimpleX CLI 7.1.5: through an exit to smp.simplego.dev (D1), to an onion SMP relay by its onion address (D2), on two contacts on two relays with separate circuits (D3), after a warm restart (D5) and in the soak (D6). Every TCP connect of the board went to a Tor relay in the consensus; 0 DNS, 0 UDP, no SNTP (D4). **The soak did not pass:** 23 of 24 messages in each of d6-r2 and d6-r3; both times the core dropped a message it could not send at once (section 3.2). D6 stopped after these two failures with the same cause. Board bootstraps used: 11 of 30 (10 runs, one panic restart).

## 1. Tests (board, live Tor)

Times from the send to the arrival on the other side, then to the delivery receipt. All runs, failed ones included: `experiments/arti-p4-smp/evidence/runs-086.json`.

| Test | Run | Result | First relay | Board → CLI (receipt) | CLI → board (receipt) |
|---|---|---|---|---|---|
| D1 exit | d1-r1 | PASS 3/3 each way once; then the lab app's `torcheck` overflowed the console stack (panic). Moved to a PSRAM worker task | 40.4 s | 1.2–6.9 s | 0.85–1.0 s (2.0–2.2 s) |
| D1 exit | d1-r2 | PASS 3/3 each way once, no panic | 43.2 s | 1.5–5.5 s (7.4–9.3 s) | 3.4–4.0 s (4.6–5.4 s) |
| D3 two relays | d1-r1, d1-r2 | PASS 2/2 each way per run; 6 streams, 2 circuits per relay, no circuit shared between relays | | 1.7–9.6 s (no receipt, item 3.3) | 0.75–1.1 s (2.1–2.5 s) |
| D4 outside Tor | d1-r1/r2, d5-r2, d6-r2/r3 | PASS: lwIP counted 2–4 TCP connects per run, 0 DNS, 0 `getaddrinfo`, 0 UDP; where checked (d1-r2, d5-r2, d6-r2/r3) every target is a relay in the consensus, 0 other | | | |
| D2 onion | d2-r1 | FAIL (PC): CLI direct by DNS name could not join; the board's invitation names only the onion address | | | |
| D2 onion | d2-r2 | PASS 3/3 each way once; CLI through the PC twin's SOCKS port (first join failed on the PC) | 46.4 s | 1.3–8.4 s (6.1–15.7 s) | 3.4–5.3 s (4.6–6.5 s) |
| D2 onion | d2-r3 | PASS 3/3 each way once; CLI through the official Tor; all 3 board streams to the onion address | 46.0 s | 1.5–9.7 s (6.6–14.0 s) | 3.6–4.2 s (5.1–5.7 s) |
| D5 warm restart | d5-r1 | FAIL (PC): the CLI refused its restart (server added twice); board fine | | | |
| D5 warm restart | d5-r2 | PASS: warm start, both contacts and keys kept (PQ on contact 1), messages both ways once | 41.3 s | 3.9 / 8.4 s (7.8 s) | 1.0 / 3.8 s (2.3 / 5.3 s) |
| D6 soak | d6-r1 | FAIL (PC): Windows reset both CLI WebSockets; runner stopped | | | |
| D6 soak | d6-r2 | FAIL 23/24: board → CLI 11/12 (the one sent 2 s after the WLAN loss was marked failed by the core, item 3.2); 16 min receive stall on the main stream (section 4). Passed: 0 duplicates, WLAN back in 1.6 s and relay in 9 s, 1 diff update + save, 17/17 streams | 41.3 s | 3.9–12.0 s (7.5–31.7 s) | 0.9–3.8 s (2.1–5.0 s); 135 s in the stall |
| D6 soak | d6-r3 | FAIL 23/24: board → CLI 11/12; the first message (66 s, during the first directory download) found no relay: three exits in a row could not reach smp.simplego.dev ("operation timed out at exit"), and the core marked it failed (item 3.2). Passed: CLI → board 12/12, 0 duplicates, WLAN loss between messages (Wi-Fi back in 1.7 s, relay in 26 s), 2 directory updates + 1 save, no stall, no panic | 41.8 s | 3.6–9.4 s, once 16.8 s (7.3–20.5 s) | 0.8–3.5 s (1.9–7.4 s) |

## 2. Memory, Tor and core together

"Tor heap": Arti's allocator counter. "Core and rest": PSRAM in use minus Tor heap (core, wolfSSL, app, IDF). Internal RAM is the whole system above idle Wi-Fi; it cannot be split by owner.

| Moment | Free PSRAM | Largest block | Internal above idle | Tor heap | Core and rest |
|---|---|---|---|---|---|
| Start (8 s) | 22.8–22.9 MB | 22.02 MB | 29.7–29.8 KB | 4.39 MB | 1.07–1.12 MB |
| Two contacts, settled | 12.05–12.23 MB | 4.33–4.72 MB | 73.1–76.5 KB | 14.02–14.15 MB | 2.10–2.15 MB |
| Same, after the snapshot save (end of D6) | 15.68–15.74 MB | 9.7–10.22 MB | 79.2–79.8 KB | 10.49–10.56 MB | 2.11–2.13 MB |
| PQ handshake (overlapping the update) | 8.13 MB | 4.33 MB | 74.1 KB | 18.07 MB | 2.15 MB |
| Directory update (diff 50–85 KB) | 5.66–5.90 MB | 11.27 → 4.33–4.72 MB | | 13.37 → **20.24–20.38** → 14.1 MB; after a save 10.58 → **20.47** → 10.62 MB | |
| Snapshot save (50 s, 6.2 MB written) | | | | 14.80–14.84 → 15.55–15.60 → 10.54–10.60 MB | |
| Lowest, all runs | **5.66 MB** | **3.6 MB** | min. free 146.7 KB | peak 20.47 MB | max 2.15 MB |

The core costs about 1.1 MB PSRAM and 45 KB internal RAM for two contacts. Tor dominates; its peak is the diff update.

## 3. Proposal for the Phone chat (core not changed)

1. **A dead receive direction is never detected.** `smp_tasks.c` sends PING every 30 s and only warns after 60 s without PONG, and the warning cannot fire: each PING resets it. In d6-r2 the core sent 32 PINGs (525 KB) into a stream that returned nothing for 16 min. Proposal: remember the time of the first PING not followed by any received frame; at 60 s treat it as a read error and take the existing `Connection lost` reconnect path (what the SimpleX agent's ping timeout does).
2. **A message sent while the transport is not ready is lost.** `app_process_send_queue` marks it `MSG_STATUS_FAILED` (red X) when `peer_send_chat_message` cannot reconnect and never retries. In d6-r2 it was a message sent 2 s after the WLAN loss, in d6-r3 one whose relay three exits in a row could not reach. Over Tor this happens on every network change and every unlucky exit. Proposal: if nothing was encrypted or written yet, keep it in a small outbox as `PENDING` and send it after the next `Relay connected`.
3. To look at: CLI receipts for the contact the board joined (CLI B, second relay) never reached the board (0 of 15 in d5-r2, d6-r2, d1-r2 and d6-r3; both CLIs have the same receipt settings), while receipts for contacts the board invited did. In d2-r2 the board sent to the CLI's queue by its DNS name although the queue also lists the onion address; in d2-r3 it used the onion. Both stayed inside Tor.

## 4. Receive stall during the directory update (d6-r2)

Once in all runs: in d6-r2, from about 80 s (during the diff update) to 1029 s, the main SMP stream delivered no byte; then Arti ended it with an I/O error, the core reconnected and every waiting message arrived once. **Arti delivered nothing; the core kept reading:** the transport's reader counts what it takes from Arti's stream, and that count stood still, and its 32 KiB buffer was empty when the error came. Writes went on: the stream accepted 525 KB, twice Tor's stream window (500 cells), so the far end kept taking data while nothing came back. Other circuits worked meanwhile. **memquota is not involved:** the lab limits Arti's memory quota on the board to 8 MiB (`MEMORY_MAX` in `board_smp.rs`, low water 6 MiB, far below Arti's default), and no run logged a reclamation (Arti logs it at INFO). The update caused no failed allocation. The cause lies beyond the board, at the exit or SMP server end of that stream. d6-r3, the same hour with per-stream counters (`arti_rx`, `owner_rx`, `reader_full`), had no stall: the main stream received at least every 30 s through two updates and the reader never waited for room. Arti's limits were not changed.

## 5. Open

- **F, update window ≤ 15 MB: missed.** The writer already builds the slot from the old slot plus the new texts (`dirflash::save`, 64 KiB chunks); the save costs +0.76 MB (14.80 → 15.55 MB). The window peak of 20.2–20.5 MB is the diff update itself, even when it starts from a settled 10.6 MB (d6-r3: +9.9 MB); the #085 statement that it was the save is wrong. Twin attribution: new consensus parsed 6.4 MB, old text inflated 3.6 MB, new text 3.6 MB, diff line buffer 1.4 MB, new partial netdir 2.6 MB. Candidates (not built): drop the old text once the diff is applied, apply the diff without the reversed line buffer, save the new text at once instead of 600 s later.
- **G2, Accept-Encoding** (`evidence/g2-decoders.json`): with Arti's header a cache answered `x-tor-lzma` for diff and consensus. liblzma needs 8.42 MB (one 8.39 MB block) even for an 18 KB diff, the zstd stream decoder 4.68 MB (one block), one-shot zstd 96 KB, pure-Rust lzma-rs 154 KB (diff) to 4.2 MB (consensus); after an update the largest free block is 4.3–4.7 MB. Proposal (not built): send the standard header; decode xz with lzma-rs (dictionary bounded by the object size limit) and zstd one-shot into the buffer the client fills anyway; anything larger fails like a failed download and the next cache is asked.
- **G1** done: the upstream draft says two tests, has no internal references; upstream `main` (`fedf5422`, 2026-12-09) is unchanged and the patch applies. Not submitted.
- **PC twin SOCKS:** its onion connects failed intermittently ("tor operation timed out", descriptor fetches over too-short circuits). PC side only; not debugged further (#086 addendum 2).

## 6. Flash method and PC side

`run086.py install` (`board086.py`, esptool 5.7) writes only the partition table (0x8000) and the app (0x10000): normal app flash, no chip erase. Every step checks chip, private base MAC, 32 MiB flash and that `nvs_keep` (0x9000) and `phy_init` (0xf000) equal the private backup: all PASS. The core's NVS is a new 1 MiB partition (0x1850000), erased only by explicit `erase --core-nvs`; `tor_state` and `tor_dir` kept their #084 offsets. No eFuse, Secure Boot or flash encryption change; COM14 never opened. D2's CLI used the Tor Expert Bundle 16.0.4 for Windows from torproject.org, signature checked against the Tor Browser Developers key (EF6E 286D DA85 EA2A 4BA7 DE68 4E2C 6E87 9329 8290), client only, SOCKS on loopback, in the lab on D:.
