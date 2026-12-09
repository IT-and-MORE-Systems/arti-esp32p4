# Engineering Communication #083 — Warm start from flash works; the first consensus update runs out of PSRAM

**The board starts Tor from flash with the same Guards every time. The Guard state is committed before use and survives every reset. The directory comes from one of two flash slots, and Arti validates it like any cached document. A warm start is ready after 34.7 s (cold 48.3 s) with no directory download. Onion circuits use vanguards-lite. The 4-hour soak fails at the first consensus update: after a cold start (F4) the allocator aborts, and after a warm start (F4b) no update can be downloaded at all. The cold-start soak does not cover the warm case, and here the warm case fails sooner. LAB ONLY.**

[Assignment #082](082-protected-warm-start.md) · [Experiment](../../experiments/arti-p4-warm/README.md) · [Run summary](../../experiments/arti-p4-warm/evidence/runs-082.json) · [Image sizes](../../experiments/arti-p4-warm/evidence/image-sizes-082.txt) · [Flash split](../../experiments/arti-p4-warm/evidence/flash-split-082.txt)

## Results

**37 of 40** board attempts (3 left unused), 4 of 10 on the PC. Final image b6 (app 4,600,368 B).

| Step | Result |
| --- | --- |
| A Vanguards, compression | vanguards-lite: onion paths use lite stems (COM8 and PC counters). Directory downloads accept deflate, zstd and xz. |
| F1 Cold start, then 5 warm starts | pass 6 of 6, with the same Guards loaded every time |
| F2 Reset during a write, 3 × Guard state, 3 × directory, then a correct start | pass: every reset hit an open write. The state stayed valid and the directory fell back to the previous slot. |
| F3 20 onion connections, about 50 s apart | pass 20 of 20, median 1.2 s, maximum 12.6 s |
| F4 4 h from a **cold** start: a stream every 5 min, 2 WLAN losses, a consensus update | **fail after 2 h 8 min**, at the first consensus update: a 256 KiB allocation failed and the allocator aborted. Before it, slots 1–25 passed (27 of 27 streams) and the first WLAN loss was bridged. |
| F4b the same from a **warm** start (one attempt) | **fail: no update possible.** The stored consensus was nearly 3 h old, so Arti began its update at once. Every download failed ("can't allocate memory" while decompressing, or a timeout), and Arti kept retrying with its own backoff. Streams kept working on the old consensus, 9 of 9. After 36 min the board restarted without panic output while the PC lost the serial port; the ROM reset reason was not captured, so the cause is open. Tor did not start again. |
| F5 Peer-side capture | **open**: the PC's Ethernet port does not see the board's WLAN traffic. The leak test is still to do. |

**Around the update** (from the 5-minute resource rows in the run summary):

| | Before | During | After |
| --- | --- | --- | --- |
| F4 (cold) | free 9.74 MB, largest block 8.65 MB, 0 failed allocations | the first download aborts on a 256 KiB request | CPU halted |
| F4b (warm) | at ready: free 6.23 MB, largest 5.11 MB, 0 failed | 36 min of failed downloads: free 9.3–9.7 MB, largest 3.60 MB, failed allocations 16 → 35; streams 9 of 9 | board restart at 36 min, cause open |

**Why the update does not fit.** Arti 0.49.0 asks for a diff (`X-Or-Diff-From-Consensus`), but hashes the consensus "signed part" without the `directory-signature ` token (`tor-dirmgr/src/state.rs`, split at `unsigned_body_len`; unchanged upstream code). Tor caches index diffs by the digest through that token (`router_get_networkstatus_v3_signed_boundaries`, `LABEL_SHA3_DIGEST_AS_SIGNED` in `consdiffmgr.c`). This was checked on a stored consensus: Arti's digest covers the text up to the newline before the token. The cache therefore finds no diff and serves the full document (`find_best_diff` falls back to `find_best_consensus`). Both PC updates were full consensuses (3.57 MB). The stock arti 2.9.0 has the same defect. Each update holds the old directory and the new one at the same time; on the PC the update window peaked 10.9 MB above the settled heap, a snapshot save included. With 18.5 MB settled, the board does not have that.

Failed runs and their fixes (attempt numbers in brackets, images b2 → b6):

- [1] C code in the Rust archive used `malloc`, which is internal-only with `SPIRAM_USE_CAPS_ALLOC`, so decompression failed. Its `malloc`/`calloc`/`realloc` now go to PSRAM (`objcopy --redefine-sym`).
- [3–7] The stored directory overflowed the `main` stack while being parsed. It now loads on a 48 KiB PSRAM-stack thread. The runner now stops after the first failure.
- [8] An exit stream failed in TLS (one network failure; attempts 9–14 passed on the same image).
- [18–19] After a warm start, zstd could not get its 2 MB window block (largest free block 1.5–3.6 MB). The slots now use deflate level 4 (183 KB smaller image), and a save waits for 8 MB of free PSRAM. F1 and F2 then ran again on b6 [20–32].
- [35] With `HEAP_TASK_TRACKING` the board was too slow: downloads timed out, bootstrap took 1,144 s, and the run hit its time limit. Not repeated.
- [36] F4 and [37] F4b, see above. The runner stopped on the serial exception without writing its receipt; it now records `host_error` and keeps the capture (the F4b receipt was written afterwards and says so).

**The onion outlier of #081 (100.6 s).** Connection 20 of F3 (12.6 s) shows the mechanism. The cached descriptor listed introduction points the service no longer used. Arti tried six of them, and each refusal came within 0.5–1.5 s. Arti then fetched the descriptor again and connected. If those refusals had been timeouts, the same sequence would add up to about 100 s. This is the most likely cause, not a proof, because #081 had no phase counters. It is Arti's normal retry order, not a board effect.

## Time

| From Tor start (g-warm1) | Time | Work |
| --- | --- | --- |
| 0–0.1 s | 0.1 s | open the state, load the Guards |
| 0.2–7.3 s | 7.1 s | read the slot (1.0 s), inflate 8.75 MB (6.1 s) |
| 7.4–21.1 s | 13.6 s | Arti parses the stored consensus and checks its signatures (no network) |
| 21.1–33.8 s | 12.7 s | Arti parses 9,941 stored microdescriptors |
| 33.8–34.7 s | 0.9 s | first channel to the Guard |

Warm starts take 34.6–34.9 s, and 33 s of that is CPU work on stored text. A cold start takes 48.3 s (bootstrap 46.7 s). Each directory snapshot writes 2.17 MB in 64 KiB chunks, at most 405 ms per chunk, in the flash owner task. No run hit the watchdog.

## Memory

| | Cold | Warm |
| --- | --- | --- |
| Tor heap peak / settled | 20.1 / 19.0 MB | 24.8 / 18.7 MB |
| Lowest free PSRAM / largest free block | 8.05 / 7.73 MB | 2.85 / 1.67–3.60 MB |
| Internal RAM above idle Wi-Fi, peak | 59.4 KB | 37.8–42.3 KB |

The warm peak comes from holding 8.3 MB of stored text while Arti parses it. The settled heap is 5 MB above #081 because the RAM store keeps the microdescriptor texts for the next snapshot. They can leave PSRAM: after a snapshot is committed, the store keeps only each digest and a note of the slot that holds the text. The next snapshot then streams the still-listed entries from the old slot into the other one and adds the texts that arrived since. Arti builds new directories from its parsed copies (`fill_from_previous_netdir`), and it re-downloads any text a lookup misses. Expected: about 13 MB settled.

Stacks, lowest free: `main` 4.7 KB; Tor and Hosted tasks 1.7–3.8 KB. The flash owner uses at most 1.4 KB of its 4 KiB.

**Internal RAM goal ≤ 30 KB: not reached.** These now allocate from PSRAM: Hosted RX copies, lwIP buffers, the C code in the archive and Arti's thread stacks. Before that move the peak was 47–61 KB warm and 87–119 KB cold. TCP window 5,760 B against 32 KiB: 58.8 against 59.4 KB, but bootstrap took 66.9 s instead of 46.7 s, so 32 KiB stays. What still blocks the goal:

- Cold start: `esp_flash_read` bounces every read into PSRAM through an internal buffer of up to 16 KB. It shows during the readback after a save and during the warm load. Reading in 2 KB pieces would bring the cold peak to about 45 KB.
- F4b's failing update downloads raised the warm peak to 63.8 KB.
- Warm start: 30–37 KB stays in use with 2 sockets and 22 tasks, 7 KB of it before Tor starts. This is not attributed, because the per-task run failed. The likely parts are the Hosted TX DMA buffers, lwIP control blocks and task control blocks.

## Image, features, wear

| Build | App | xz -9e (compressed OTA estimate) |
| --- | --- | --- |
| fast (opt-level 3) | 5.77 MB | 2.44 MB |
| size (opt-level s) | 4.43 MB | 1.85 MB |
| **mix (s, hot crates at 3), final** | **4.60 MB** | **1.96 MB** |

Can leave the image without weakening Tor: SQLite (about 6 KB still linked), the zstd and xz decoders (about 70 KB) once deflate is enough, and the lab counters. Must stay: crypto, parsing, vanguards and the onion client.

Compared with arti 2.9.0, these are the same: path and Guard rules, vanguards-lite, padding, congestion control, CGO, memory quota and compression. Not built, and not visible on the wire: DNS proxy, hardening, bridges and pluggable transports, keystore. **Open, visible to the Guard and to network observers:** the TLS ClientHello. rustls 0.23.46 with ring offers X25519, P-256 and P-384, but not X25519MLKEM768, which only the aws-lc-rs provider has. The arti binary uses native-tls.

Wear:
- The Guard state is one NVS record of 6.4–7 KB (limit 32 KiB, 64 KiB total). It is written at once for a new Guard, otherwise at most every 30 min: about 50 writes and 350 KB a day, about 1.4 erases per sector a day.
- Directory snapshots come at most every 3 h, into alternating 2.2 MB slots: 4 erases per sector a day, about 68 years at 100,000 cycles.
- A corrupt or missing state fails closed. A clock behind the stored floor is refused.

## G. Tor next to the Phone firmware on one ESP32-P4

Sources: the published SimpleGo Phone branches (read only). The Phone runs on a JC4880P443C with 16 MB flash and 32 MB PSRAM. It already has ESP-IDF, Wi-Fi over esp_hosted and lwIP. Its provisional Tor budget is 1 MB flash, 8 MB PSRAM and 40 KB internal RAM.

| | Phone today | Tor adds (b6) | Fits |
| --- | --- | --- | --- |
| Flash, app | 2.93 MB in two 5.25 MB OTA slots | 3.9 MB per slot (Tor 2.23, crypto/TLS 0.66, other Rust 0.90, lab 0.11) | no |
| Flash, data | fully allocated (OTA, 1.5 MB C6 firmware, 2.87 MB emoji) | 0.25 MB state, 2 directory slots of about 3 MB | no |
| PSRAM | about 20 MB free with the UI | 18.7 MB settled, 24.8 MB warm peak, plus about 10 MB for an update | no |
| Internal RAM | 80–110 KB free at the low point | 38 KB (warm) to 59 KB (cold) | tight |

What it takes:
- **Flash:** a 32 MB part. On 16 MB it needs one app slot, an xz-compressed OTA slot (`bootloader_support_plus`) and a single directory slot. Arti on wolfSSL would save the second TLS stack (0.66 MB).
- **PSRAM, the real blocker:**
  - Working diffs (the digest fix): about −3.5 MB per update.
  - Microdescriptor texts out of the store: −5 MB settled.
  - Streaming the warm load: −6 MB at the peak.
  - A download buffer that does not double: no 4 MiB block.
  - Together: roughly 12–14 MB peak, still above 8 MB. The Phone's 16 MB image budget competes for the same PSRAM.
- **Internal RAM:** about 38–45 KB with 2 KB flash reads. Run a cold start while the UI is idle.
- **sg_transport API v1:** Tor runs in the same process, so nothing crosses a chip link. Streams map onto Arti data streams, isolation tuples onto isolation tokens, `status` onto bootstrap and link state.

Fixes come in #084 after the review. LAB ONLY.

## Notes added 2026-12-09 (review in [#084](084-directory-updates-that-fit.md))

The report above is unchanged. These four points correct or add to it.

1. **Diff digest defect: confirmed in source and against dir-spec.** It is new in tor-dirmgr 0.49.0; 0.48.0 does not use `unsigned_body_len`. The signed part of a consensus runs through `directory-signature ` including the trailing space (Arti's own `tor-consdiff` hashes it that way when it generates a diff). Fixed in #085.
2. **The 81 s onion connection in F4 has phase counters.** The descriptor was freshly fetched, six introduction attempts failed, and one introduction circuit cost a 60 s timeout. The cause is therefore not only a descriptor cached on the board, and the "most likely" mechanism in the paragraph on the #081 outlier does not explain F4.
3. **Section G, PSRAM.** `SPIRAM_XIP_FROM_PSRAM` copies code and constants into PSRAM, so Tor costs about 3.9 MB on top of its heap. The Phone's "about 20 MB free" is outdated: its current build has almost no PSRAM reserve left.
4. **F4b restart.** The CH343 is a separate chip, and a panic halts this build, so USB or power is more likely than firmware as the cause of the restart. Not proven.
