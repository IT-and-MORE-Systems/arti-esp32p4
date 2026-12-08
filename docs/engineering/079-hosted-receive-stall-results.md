# Engineering Communication #079 — Hosted receive stall fixed, Tor link channel runs on COM8

**The Tor link channel on COM8 now authenticates, survives station loss and authenticates again: 3 of 3 channel-loss runs passed on the final combination. held and linger passed on the same Hosted base.**

The final combination is the corrected Hosted host overlay with the ESP32-C6 updated to esp_hosted 3.1.0. [Assignment #078](078-hosted-receive-stall.md) · [Results #077](077-bcd-infrastructure-wlan-results.md)

## Cause: confirmed in source, by host test and by the counters; the stall itself was not reproduced on the board

- **Source** (esp-hosted-mcu `235aca9`):
  - The init event handler sets the RX staging target to `MAX_SDIO_BUFFER_SIZE` = 1,536 bytes when the co-processor sends no `EH_PRIV_TRANS_SDIO_MODE` TLV.
  - After preallocation, `sdio_rx_get_buffer()` returns NULL for any larger read.
  - The read task then logs "skipping read", releases the driver lock and continues without advancing `sdio_rx_byte_count`. Every later pending length includes the skipped bytes, so the stall is permanent.
- **Old C6 on the board:** it sends no TLV and reports no version (version rc −1, mode 0, TX queue 0). The staging target was 1,536 bytes, as predicted.
- **Host test** ([test_hosted78.py](../../experiments/arti-p4-network/hosted78/test_hosted78.py), [records](../../experiments/arti-p4-network/review-078/host-test.json)): the real generated sources run against a simulated SDIO slave.
  - The pinned host skips the 1,609-byte read, then 2 more reads, and delivers nothing.
  - The corrected host delivers 1,494, 91, 88 and 88 bytes in order.
  - Controls cover single frames, a CP that sends the TLV (streaming and packet mode), and a 36 KiB overflow.
- **On the board:**
  - In fix-run1 the old C6 delivered one read of exactly **1,609 bytes**. The pinned host would have skipped it. The corrected host staged it dynamically and both legs authenticated.
  - Both count-only runs passed, because no read exceeded 1,506 bytes.
  - B therefore did not show the expected stall: the aggregate depends on timing and does not occur in every run. This contradicts the B1 expectation, not the mechanism.
- **TX question, still open:** the pinned code releases `SDIO_DRV_LOCK` before it skips, so the read path holds no lock that blocks TX. No skip happened on the board, so `tx_after_skip` stayed 0 and cannot answer the question. Why #076 saw no board FIN or RST remains unexplained.

**Correction to #077:** 536-byte retransmissions were lost too and the board went silent, so packet size alone is not the cause. This fits the mechanism: after one skipped read, the byte count no longer advances, and every later read is refused whatever its size.

## Host fix (isolated overlay, shared ESP-IDF unchanged)

[generate.py](../../experiments/arti-p4-network/hosted78/generate.py) produces two variants from hash-pinned inputs. The **count** variant is the original logic plus counters. The **fix** variant adds:

- staging target 0 (dynamic) when the TLV is missing in streaming mode;
- an upper bound of 32 KiB;
- allocate-before-free;
- a drain of a read that cannot be staged, which advances the byte count;
- the backport of upstream `200b5f5` (SDIO CRC recovery);
- the #070 RPC fix.

At boot the image emits whether the TLV was seen, the mode, the TX queue size, SW_AGGR and the staging target. Counters are emitted after boot, after each leg and at cleanup. The Rust archives were reused unchanged: #055 channel, #060 held and linger.

## C6 update to 3.1.0

A separate updater application ([updater.c](../../experiments/arti-p4-network/hosted78/updater/main/updater.c)) embeds the 3.1.0 co-processor image (`4207d73e…`, 1,163,040 bytes) and installs into the factory slot. No partition was changed. The update took **one attempt**:

1. The image check passed: chip ESP32-C6, appended SHA-256.
2. OTA begin rc 0; 1,163,040 bytes written in 1,488-byte chunks; end rc 0; 8.1 s.
3. Activate was skipped, because the old C6 reports no version.
4. Restart.

**Afterwards the C6 reports 3.1.0** (version rc 0, chip 13). It now sends the TLV: streaming mode, TX queue 11, SW_AGGR negotiated, staging target 15,872 bytes. No storage call.

## Every run

All runs used the infrastructure WLAN path of #074 and #076 with the controlled local fixture. Times are device µs to authentication.

| Run | Image / C6 | Verdict | Target | Largest read / multi-frame reads | Skipped / drained | Leg 1 / leg 2 authenticated | Owners |
| --- | --- | --- | ---: | --- | --- | --- | --- |
| count-run1 | count / old | **PASS** | 1,536 | 1,506 / 1 | 0 / 0 | 44,773 / 46,399 | 0 |
| count-run2 | count / old | **PASS** | 1,536 | 1,506 / 1 | 0 / 0 | 39,969 / 46,430 | 0 |
| fix-run1 | fix / old | **PASS** | 0 | **1,609** / 2 | 0 / 0 | 40,044 / 63,628 | 0 |
| updater-run1 | updater | C6 → 3.1.0 | — | — | — | no TCP | — |
| fix-run-d1 | fix / 3.1.0 | **PASS** | 15,872 | 1,832 / 1 | 0 / 0 | 51,939 / 64,702 | 0 |
| fix-run-d2 | fix / 3.1.0 | **PASS** | 15,872 | 1,508 / 0 | 0 / 0 | 45,130 / 60,412 | 0 |
| fix-run-d3 | fix / 3.1.0 | **PASS** | 15,872 | 1,832 / 1 | 0 / 0 | 56,991 / 63,892 | 0 |
| held-run1 | held + fix / 3.1.0 | **PASS** | 15,872 | 456 / 0 | 0 / 0 | unrelated echo 23,291 (bound 450,000) | 0 |
| linger-run1 | linger + fix / 3.1.0 | **PASS** | 15,872 | 508 / 0 | 0 / 0 | native wait entered, close rc 0 | 0 |

- In every channel-loss run:
  - station loss was observed;
  - the station reassociated;
  - the first leg was released by `closed-after-station-loss`;
  - the board closed leg 2 with FIN and RST.
- Read failures, allocation failures and TX failures were 0 in every run.
- One earlier attempt of fix-run1 was refused by the runner before any connection, because a source was not yet committed.

**Connections: 16 of 20 used** (8 runs × 2 legs). #049 was restored and verified once at the end: the image, the table, all 262,144 Guard bytes, and a recovery boot PASS with 0 storage calls. [Observations](../../experiments/arti-p4-network/review-078/observations.json) · [Manifest](../../experiments/arti-p4-network/review-078/manifest.json)

## Scope and what still blocks a Tor bootstrap

The capture is peer-side only. It makes no whole-device and no no-leak claim. The serving AP is unverified. These are single runs per case, and the cases are the controlled local fixture, not a relay.

What still blocks a bootstrap:

- **Not tested:** circuit creation (CREATE2/ntor) and directory bootstrap. Both need public relays, which were not authorized.
- **Not allowed:** persistent guard and state writes. The Guard partition stays write-protected.
- **Latent on unpatched hosts:** any board with an old C6 and the pinned host still carries the stall. The corrected overlay or a C6 that sends the TLV is required.

## Upstream issue draft (esp-hosted-mcu, already reported upstream)

This is already reported upstream as espressif/esp-hosted-mcu#259. Its maintainer confirmed the same approach: staging target 0 when the TLV is missing. #259 does not state a fix for the skipped read itself, which our overlay drains. No new upstream issue was opened. The draft below is kept for reference.

> **SDIO host: RX stalls permanently when the co-processor omits the SDIO mode TLV and one read exceeds 1,536 bytes**
>
> Version: host 3.1.0 (`235aca9`) on ESP32-P4, SDIO 4-bit, streaming mode; ESP32-C6 slave firmware older than 2.6 that sends no `EH_PRIV_TRANS_SDIO_MODE` TLV and no version.
>
> 1. Without the TLV, `eh_host_mcu_transport_init_event.c` passes `MAX_SDIO_BUFFER_SIZE` (1,536) to `eh_host_bus_sdio_set_rx_staging_target()`.
> 2. After preallocation, `sdio_rx_get_buffer()` in `eh_host_bus_sdio.c` returns NULL for a larger read.
> 3. `sdio_read_task` logs "rx_get_buffer(...) failed; skipping read" and continues without advancing `sdio_rx_byte_count`. The next pending length includes the skipped bytes, so every later read fails too, and all RX stops.
>
> Two TCP segments of 1,440 and 37 bytes queued together give one 1,609-byte read and trigger it.
>
> Suggested fix: keep staging dynamic (target 0) when the TLV is missing in streaming mode, with an upper bound. Drain a read that cannot be staged, and advance the byte count, instead of skipping it.
>
> A host-side reproduction against a simulated slave is available.
