# Engineering Communication #083 — Warm start from flash with vanguards-lite: same Guards, stored directory, 35 s to ready

**The board now starts Tor from flash. The Guard state is committed before use and survives every reset; the directory comes from one of two flash slots and Arti validates it like any cached document. A warm start is ready after 34.6–34.9 s (cold 48.3 s), loads the same Guards every time and downloads no directory. Onion circuits use vanguards-lite. LAB ONLY.**

[Assignment #082](082-protected-warm-start.md) · [Experiment](../../experiments/arti-p4-warm/README.md) · [Run summary](../../experiments/arti-p4-warm/evidence/runs-082.json) · [Image sizes](../../experiments/arti-p4-warm/evidence/image-sizes-082.txt) · [Flash split](../../experiments/arti-p4-warm/evidence/flash-split-082.txt)

## Results

Attempts used: **37 of 40** on COM8 (F4b running), 4 of 10 on the PC. Final image b6 (app 4,600,368 B).

| Step | Result |
| --- | --- |
| A Vanguards, compression | vanguards-lite on: onion paths use lite stems (PC twin and COM8 counters); deflate, zstd and xz accepted for directory downloads |
| F1 Cold start, then 5 warm | pass: 6 of 6, the same Guards loaded in every warm run and unchanged after the first stream |
| F2 Reset in a Guard write ×3, in a directory write ×3, then a correct start | pass: every reset hit an open write; the state stayed valid, the directory fell back to the previous slot; the next start passed with the same Guards |
| F3 20 onion connections, about 50 s apart | pass: 20 of 20 after the start check (21 of 21 in all), median 1.2 s, maximum 12.6 s; 26 lite stems built |
| F4 ≥ 4 h from a **cold** start, stream every 5 min, 2 WLAN losses, consensus update | **fail at the first consensus update (2 h 8 min)**: slots 1–25 passed, 27 of 27 streams, the first WLAN loss was bridged (one connect waited for the link, none refused). Arti then started its first update, a full consensus; a 256 KiB allocation failed, the allocator aborted and the CPU halted. Free PSRAM before the update: 9.7 MB, largest block 8.65 MB, Tor heap 18.5 MB. The second WLAN loss was not reached. |
| F4b the same from a **warm** start (addendum 2) | TBD |
| F5 Peer-side capture | **open**: the PC's Ethernet port does not see the board's WLAN traffic (no mirror port, no admin rights). The leak test is still to do. |

Failed runs and the fix for each:

Images b2 → b6 (attempt numbers in brackets). `AtomicU64` does not exist on riscv32, so the lab counters are 32-bit.

- **[1] Directory compression in internal RAM:** C code in the Rust archive called plain `malloc`, which is internal-only with `SPIRAM_USE_CAPS_ALLOC`; zstd and the download decompressor failed. The archive's `malloc`/`calloc`/`realloc` now go to PSRAM (`objcopy --redefine-sym`).
- **[3–7] Warm start stack overflow:** parsing the stored directory overflowed the `main` task. The load runs on its own 48 KiB PSRAM-stack thread. The script repeated the failing run five times; it now stops on the first failure.
- **[8] One exit stream failed in TLS** (single network failure; the same image passed attempts 9–14).
- **[18–19] Save after a warm start:** zstd level 3 needed a 2 MB window block; after a warm start the largest free PSRAM block is 1.5–3.6 MB. The slots now use deflate (level 4, state in small blocks), which also removed 183 KB of zstd encoder. A scheduled save waits while less than 8 MB PSRAM is free. The directory code changed, so F1 and F2 ran again in full on b6 [20–32].
- **[35] Per-task heap diagnosis:** with `HEAP_TASK_TRACKING` the board became so slow that directory downloads timed out (bootstrap 1,144 s) and the run hit its limit before printing. Not repeated, to keep attempts for F4.

**The onion outlier (#081: 100.6 s).** The phase counters show the mechanism in connection 20 (12.6 s). The cached descriptor still listed introduction points the service no longer used. Arti tried six introductions, each refused within 0.5–1.5 s, then fetched the descriptor again (one fetch failed, the next one passed) and connected. When the refusals come back fast, this costs seconds. If introduction or descriptor circuits time out instead, the same sequence adds up to the 100 s of #081. That run had no phase counters, so this is the most likely cause, not a proof. Other connections: the first one took 6.3 s (descriptor fetch 2.5 s), 18 reused the descriptor (1.0–1.6 s), and one needed a new introduction circuit (3.0 s). Nothing in this pattern is specific to the board: it is Arti's normal retry order.

## Time

| | Cold (g-cold) | Warm (g-warm1–5, g-after) |
| --- | --- | --- |
| Directory load (read 1.0 s, inflate and parse 6.1 s) | — | 7.3 s |
| Bootstrap call to 100 % | 46.7 s | 26.1–26.3 s |
| Ready from boot | 48.3 s | 34.6–34.9 s |
| Directory downloads | consensus, certificates, microdescriptors | none |

A warm start still makes one connection to its first Guard and checks that the stored consensus is live. Directory slot write: 2.17 MB stored for 8.75 MB of text, 35 chunks of 64 KiB, at most 405 ms per chunk in the flash owner task; no watchdog event in any run.

**Where the 34.7 s of a warm start go** (g-warm1, from the Tor start; the station had its IP 3.7 s after boot):

| From | To | Time | Work |
| --- | --- | --- | --- |
| 0 | 0.14 s | 0.1 s | open the state, load the Guards |
| 0.2 s | 7.3 s | 7.1 s | read the slot (1.0 s), inflate 8.75 MB and split the container (6.1 s) |
| 7.4 s | 21.1 s | 13.6 s | Arti parses the stored consensus and checks digests and signatures (0 connections, 0 bytes) |
| 21.1 s | 33.8 s | 12.7 s | Arti parses 9,941 stored microdescriptors and builds the directory |
| 33.8 s | 34.7 s | 0.9 s | first channel to the Guard |

So 33 s of the 34.7 s are CPU work on stored text, done twice for the same bytes (inflate, then parse). Nothing waits for the network.

**Why both PC updates arrived as a full consensus.** Arti asks for a diff (`X-Or-Diff-From-Consensus`) with the SHA3-256 of the consensus "signed part" from its store. A Tor cache looks up its diffs by the digest "as signed" (`LABEL_SHA3_DIGEST_AS_SIGNED` in `consdiffmgr.c`). Tor computes that over the text through the `directory-signature` token and the space after it (`router_get_networkstatus_v3_signed_boundaries`). Arti 0.49.0 splits the text at the parser's `unsigned_body_len` (`tor-dirmgr/src/state.rs`, not changed by this lab) and hashes it **without** the token. Checked on a stored consensus: Arti's digest equals SHA3 of the text up to the newline before `directory-signature`, not Tor's boundary. The cache finds no diff for an unknown digest and serves the full document (`find_best_diff` falls back to `find_best_consensus`). A diff would also fail Arti's own base-digest check. Every update therefore costs 3.57 MB of download and one 4 MiB contiguous buffer. This is an upstream Arti matter; the fix and an upstream report belong to #084.

**How the microdescriptor text can leave PSRAM after the export.** The RAM store keeps every microdescriptor text (5.5 MB) only so that the next snapshot can write it; Arti builds new directories from the parsed copies of the previous directory (`fill_from_previous_netdir`). After a snapshot is committed, the store can drop the texts and keep only the digest, the listed-time and a mark "in slot N". The next snapshot then streams the still-listed entries from the current slot into the other slot (inflate, filter, deflate; the slots already alternate) and adds only the texts that arrived since, about one hour of churn. A store lookup for a dropped text returns "missing", and Arti then downloads it as it does today. Expected effect: settled heap from 18.7 to about 13 MB, warm peak about 6 MB lower if the warm load also streams instead of holding all 8.3 MB of text.

## Memory and stacks

| | Cold | Warm |
| --- | --- | --- |
| Rust heap peak / settled (PSRAM) | 20.1 / 19.0 MB | 24.8 / 18.7 MB |
| Lowest free PSRAM (29.0 MB before Tor) / largest block | 8.05 / 7.73 MB | 2.85–2.90 / 1.67–3.60 MB |
| Internal RAM beyond idle Wi-Fi at the peak | 59.4 KB | 37.8–42.3 KB |

The warm peak holds the 8.3 MB of stored text while Arti builds its directory from it. Settled heap is 5 MB above #081 because the RAM store now keeps the microdescriptor texts for the flash snapshot. Stacks (lowest free over all b6 runs): `main` 4.7 KB, the flash owner uses at most 1.4 of its 4 KiB, Tor and Hosted tasks keep 1.7–3.8 KB; the PSRAM stacks of Arti's threads were not sampled.

**Internal RAM goal (≤ 30 KB beyond idle Wi-Fi): not reached. Best value 37.8 KB (warm), 58.8–59.4 KB (cold).** Moved to PSRAM in #082: C allocations of the Rust archive, Hosted RX frame copies, lwIP buffers (`SPIRAM_TRY_ALLOCATE_WIFI_LWIP`), Arti thread stacks; the flash owner stack went from 8 to 4 KiB. Before these moves (b2–b4) the peak was 47–61 KB warm and 87–119 KB cold.

| TCP window | Bootstrap (cold) | Internal peak (cold) |
| --- | --- | --- |
| 32 KiB (final) | 46.7 s | 59.4 KB |
| 5,760 B | 66.9 s | 58.8 KB |

With pbufs in PSRAM the window no longer costs internal RAM, only time; 32 KiB stays. What still blocks 30 KB:

- **Cold: flash reads into PSRAM, 16 KB transient.** `esp_flash_read` bounces a read into PSRAM through an internal buffer of up to 16 KB. The readback of each 64 KiB slot chunk after a save takes the full 16 KB and makes the cold peak (59 KB); the warm load shows the same jump (to 27 KB). Reading in 2 KB pieces in the flash owner would bring the cold peak to about 45 KB. Not built: an image change needs five acceptance attempts, which F4 needed.
- **Warm: 30–37 KB steady** with 2 relay sockets and 22 tasks, already 7 KB before the first Tor call (flash owner stack and queues). Without the per-task run this rest is not attributed; candidates are the Hosted TX buffers (DMA-capable, internal by design, up to 11 × 1.6 KB), lwIP control blocks and mailboxes per socket, and the task control blocks of Arti's threads.

## Image size

| Build | App | xz -9e (compressed OTA estimate) |
| --- | --- | --- |
| fast: opt-level 3 throughout | 5.77 MB | 2.44 MB |
| size: opt-level s throughout | 4.43 MB | 1.85 MB |
| **mix: s, hot crates at 3 (final)** | **4.60 MB** | **1.96 MB** |

Can leave without weakening Tor: SQLite (`static-sqlite`, only about 6 KB still placed: the RAM store replaced it), the zstd and xz decoders if the directory caches serve deflate (about 70 KB of their own objects), `host-*` measurement code and the lab counters. Must stay: crypto, netdoc and consensus-diff parsing, vanguards, the onion-service client.

## Feature comparison with the arti 2.9.0 binary

Equal: path selection and Guard rules, vanguards-lite, channel padding, congestion control, CGO negotiation, memory quota (explicit 8 MiB bound), compression. Also equal, and broken in both: consensus diffs are requested but never served (digest boundary, above). Not built on the board and not visible on the wire: DNS proxy, process hardening, bridges and pluggable transports (a censored network would need them), keystore (no client authorisation for restricted-discovery onion services).

**Open point, visible to the Guard and to a network observer:** the TLS ClientHello. The board uses rustls 0.23.46 with ring, which offers X25519, P-256 and P-384 only; X25519MLKEM768 exists only in the aws-lc-rs provider. The arti binary uses native-tls (OpenSSL or SChannel), whose ClientHello differs again. No fix in this step.

## Writes and wear

- Guard state: one NVS blob of 6.4–7 KB (limits raised to 32 KiB per object, 64 KiB total). Urgent write before a new Guard is used, otherwise at most one write per 30 min: 6 writes in a cold run, 1–2 per warm run, at most about 50 per day, about 350 KB per day into the 256 KiB `tor_state` partition: about 1.4 erase cycles per sector per day, decades at 100,000 cycles.
- Directory: at most one snapshot per 3 h when a newer consensus exists, alternating slots, 2.2 MB each: at most 8 per day, 4 erases per sector per day, about 68 years at 100,000 cycles.
- A corrupt or unreadable state fails closed (PC twin: corrupt and missing records refuse to build circuits). A wall clock behind the stored floor is refused.

## G. Tor next to the Phone firmware on one ESP32-P4

Sources: the published SimpleGo Phone branches, read only (no COM14). The Phone board is a JC4880P443C with 16 MB flash and 32 MB PSRAM. The Phone already runs ESP-IDF, Wi-Fi over esp_hosted to the C6 (SDIO) and lwIP, so Tor adds only its own share. The Phone's provisional Tor budget is 1 MB flash, 8 MB PSRAM and 40 KB internal RAM.

| | Phone today | Tor adds (b6) | Fits? |
| --- | --- | --- | --- |
| Flash, app | 2.93 MB in two 5.25 MB OTA slots | 3.9 MB per slot (Tor 2.23, crypto/TLS 0.66, other Rust 0.90, lab 0.11) | no: about 6.8 MB per slot |
| Flash, data | fully allocated (2 × 5.25 OTA, 1.5 C6 firmware, 2.87 emoji) | 0.25 MB state, 2 directory slots of about 3 MB | no |
| PSRAM | about 20 MB free with the UI | settled 18.7–19.0 MB, peak 20.1 (cold) / 24.8 MB (warm), plus one 4 MiB block for a full consensus | no |
| Internal RAM | low point 80–110 KB free | peak 37.8–42.3 KB (warm), 59.4 KB (cold) beyond idle Wi-Fi | tight: 20–70 KB left |

What it takes:

- **Flash:** a 32 MB flash part (as on COM8), or on 16 MB one app slot plus an xz-compressed OTA download slot (Espressif's `bootloader_support_plus`; the Tor image compresses to 1.96 MB), with directory storage reduced to one slot. Two TLS stacks (the Phone's wolfSSL, Tor's rustls/ring) cost 0.66 MB; a shared one would need a wolfSSL backend for Arti.
- **PSRAM, the real blocker:**
  - Keep microdescriptor texts deflated in the RAM store, or export them from the running directory instead of holding a second copy: −5 MB settled.
  - Stream the stored directory into Arti instead of holding 8.3 MB of text: −6 MB at the warm peak.
  - Grow the download buffer without doubling: removes the 4 MiB contiguous block.
  - Together about 12–14 MB peak, still above the 8 MB budget.
  - The Phone's 16 MB image budget (`SG_IMAGE_MEM_BUDGET`) competes for the same PSRAM.
- **Internal RAM:** about 38 KB (warm) and, with 2 KB flash reads, 45 KB (cold) beyond idle Wi-Fi, against the Phone's low point of 80–110 KB free. A cold start (first boot, or a lost directory) should run while the UI is idle.
- **sg_transport API v1:** Tor runs in the same process, so nothing crosses a chip link. `open`/`read`/`write`/`shutdown`/`close` map onto Arti data streams, isolation tuples onto Arti isolation tokens, and `status` onto bootstrap and link state.

LAB ONLY. Nothing here is a product setting.
