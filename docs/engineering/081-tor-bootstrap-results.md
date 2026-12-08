# Engineering Communication #081 — Live Tor on the ESP32-P4: bootstrap, exit and onion streams pass on COM8

**The pinned Arti 0.49.0 now runs live on COM8. It bootstraps from the public Tor network, builds three-hop circuits, fetches check.torproject.org over HTTPS through an exit (`IsTor: true`) and loads the Tor Project's v3 onion site. Three cold starts passed, and so did a 30-minute run with one WLAN loss (32 of 32 streams). LAB ONLY: guard state stays in RAM.**

> **Correction (#082).** The onion connections in this report ran without vanguards. The board build used `default-features = false` without the `vanguards` feature, so `VanguardMode` compiled to `Disabled` only. A default Arti client builds onion-service circuits with vanguards-lite. [#083](083-protected-warm-start-results.md) enables the feature and shows lite stems on COM8.

[Assignment #080](080-tor-bootstrap.md) · [Experiment](../../experiments/arti-p4-bootstrap/README.md) · [Run summary](../../experiments/arti-p4-bootstrap/evidence/runs-080.json) · [Flash split](../../experiments/arti-p4-bootstrap/evidence/flash-split.txt)

## Results

Attempts used: **10 of 20** on the board and 4 of 10 on the PC. One further PC run stopped before any network contact.

| Step | Result | Runs |
| --- | --- | --- |
| 1 Bootstrap to 100 % | pass | 4–10 |
| 2 Three-hop circuit | pass (the exit stream's tunnel has 3 hops) | 4–10 |
| 3 HTTPS `check.torproject.org/api/ip` through an exit | pass: 200, `IsTor: true` | 4–10 |
| 4 HTTP to `2gzyxa5i…53wid.onion` (from onion.torproject.org) | pass: 200, 26,394 B | 4–10 |
| 5 Three cold starts in a row | pass, 3 of 3 | 7–9 |
| 6 30 min, one stream per minute, one WLAN loss | pass: 32 of 32, median 1.3 s, maximum 5.9 s | 10 |

Failed runs and the fix for each:

- **Run 1:** the session future overflowed the 16 KiB `main` stack. It now runs as a spawned Tokio task.
- **Run 2:** `abort()` caused by an Arti `Bug`.
  - Source: `arti-client/src/client.rs:2478` (`ClientShared::instantiate_running_inner`), message `"Client under construction"`.
  - Cause: on every first bootstrap, Arti stores this `Bug` as a placeholder `Poisoned` state and replaces it with the running state or the real error. It is **harmless**.
  - Why it aborted: `Bug::new_inner` forces a backtrace capture, and the unwinder on ESP-IDF is a stub that calls `abort()`.
  - Fix: `tor-error` captures no backtrace on `espidf`. Message and location are kept. Runs 3–10 logged no internal error.
- **Run 3:** a 64 KiB Tokio worker overflowed by about 28 KiB. Threads started by `tor_live` now get PSRAM stacks.
- **Run 4:** passed, but the socket threads' 5 ms idle sleep ran below the 10 ms FreeRTOS tick. `usleep` then busy-waits, so every idle socket occupied a core. The poll is now 10 ms, and bootstrap fell from 108.4 s to 49.4 s.

## Time

Final image, runs 7–10, measured from the bootstrap call:

| Milestone | Time |
| --- | --- |
| First channel | 0.14 s |
| Consensus downloaded | 12.1–14.1 s |
| Certificates | +1.3–2.3 s |
| Microdescriptors done | 30.3–40.1 s |

- Traffic to 100 %: 2.15 MB received, 0.54 MB sent.
- TCP window, one run each: 49.4 s with 5,760 B against 41.9 s with 32 KiB. The larger window costs 35 KB more internal RAM at the minimum and is the final setting.
- WLAN loss: the station rejoined 1.57 s after its 15 s backoff, and the next stream took 1.9 s.
- During the outage, Arti's own retry made 76 connect attempts in about 17 s. All failed on the device because there was no link. A product should signal link state to Arti.
- One onion connect took 100.6 s (run 8).

## Memory and stacks

| | Final runs 7–10 |
| --- | --- |
| Rust heap, all in PSRAM: peak / settled | 14.10–14.74 MB / 13.1–13.6 MB |
| Largest allocations | 4 MiB, 3.57 MB (consensus text), 2 MiB, 1.97 MB |
| Lowest free PSRAM (29.51 MB free before Tor) | 14.18–14.73 MB, so Tor needs up to about 15.3 MB |
| Lowest free internal RAM (321 KB free before Tor) | 235.8–256.1 KB |
| 30-minute run: heap at minute 1 / minute 30 | 13.34 / 13.32 MB |

The 30-minute figures are allocator counters from one run, not a leak proof.

**PC figures (part A).** These were measured with nightly-2026-10-23 and a partly unpinned Cargo.lock. The board uses nightly-2026-10-19 and the pinned lock.
- PC peak 16.0–16.1 MB and settled 14.6–15.0 MB, about 9 % above the board, as expected for 64-bit pointers. No repeat is needed.
- The earlier 32-bit estimate of 12–13 MB was too low.

**Stacks: size and lowest free space**

| Task | Stack | Lowest free |
| --- | --- | --- |
| `main` | 16 KiB internal | 5,304 B |
| Tokio workers | 2 × 200 KiB PSRAM | 42,612 B (162 KB used, steady over 30 min) |
| Socket threads | 12 KiB PSRAM | 9,940 B |
| `rejoin` | 4 KiB internal | 3,392 B |

**Key material in external RAM.** TLS secrets, circuit keys and ntor state already sat on the PSRAM heap in #049. Worker stacks now hold transient copies there too, and PSRAM is unencrypted in this lab.

**Tasks that must keep internal stacks:**
- every task that calls flash APIs (the cache is off during flash operations), above all the **future Guard writer** and any NVS writer;
- Hosted SDIO, lwIP `tcpip`, `esp_timer`, `ipc` and `main`.

Threads created from Tokio threads inherit the PSRAM configuration. The Guard writer must therefore be created with explicit internal stack capabilities.

## Flash

The image is 4,124,944 B in the unchanged 4 MiB factory partition, with 69 KB free. The 8 MiB allowance was not needed, and the partition table was never changed.

| Part | Size |
| --- | --- |
| Arti crates | 2.00 MB |
| Crypto and TLS | 0.60 MB |
| Other dependencies | 0.38 MB |
| Merged constants | 0.22 MB |
| Rust std | 0.16 MB |
| Async runtime | 0.09 MB |
| **Tor in total** | **3.46 MB** |
| ESP-IDF | 336 KB |
| Wi-Fi and Hosted | 167 KB |
| lwIP | 81 KB |
| Lab code | 75 KB |

**zstd and xz.** They were dropped to fit the partition.
- Every directory request now sends `accept-encoding: deflate, identity`. A default Arti build also offers `x-tor-lzma, x-zstd`.
- The directory cache (guard or fallback) sees the header inside the encrypted BEGIN_DIR stream, so it can tell this build apart from default clients.
- Downloads grow by about 5.5 % (2.15 MB here, against 2.03–2.04 MB on the PC with zstd).
- Recommendation: restore both, which costs about 45 KB, using the 8 MiB factory partition before Phone integration.

## What the Phone needs for Tor

- **Flash:** about 3.5 MB at opt-level s.
- **PSRAM:** about 15.3 MB at peak; budget 20 MB.
- **Internal RAM:** about 65–85 KB beyond idle Wi-Fi with the 32 KiB window, plus a 16 KiB main stack.

## Missing before Guard state may be persisted

1. A Guard writer with an internal stack that is serialised with flash access.
2. The durable commit path of #035–#045 wired to the live `GuardMgr`. The PC `guards.json` is 10,148 B against limits of 16 KiB per object and 64 KiB in total; growth on the board is not measured yet.
3. Trusted cold-boot time. UTC still comes from the PC.
4. Protection at rest. Guard identities can fingerprint a device.
5. Bounds on write rate and wear.

## Open

- SHA3 over the consensus and the microdescriptor parsing keep a core busy for more than 5 s. This gives two task-watchdog warnings per bootstrap, but no panic. Keccak at opt-level 3 did not remove them.
- There was no packet capture in this step, so there is no leak claim. Absence of direct connections rests on three things:
  - application streams go only through `TorClient`;
  - the relay socket provider admits only public unicast IPv4;
  - the resolver refuses every lookup.
