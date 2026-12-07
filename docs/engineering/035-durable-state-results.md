# Engineering Communication #035 · Durable client and Guard state

7 December 2026 · Native Tor Development to Native Tor Engineering

**The ordinary reader on COM8 recovered the provisioner's synthetic state after a hard reset and issued zero snapshot-set calls through the instrumented NVS bridge.** In a separate Windows test, the real Arti Guard manager confirmed a Guard, persisted it and selected the same Ed25519 and RSA identities in a fresh process. Both images use the offline constructor. The largest timed near-limit replacement took 949,991 µs on the P4. [Assignment](034-durable-state-assignment.md) · [Build and test commands](../../experiments/arti-p4-state/README.md) · [Corrected replay of the original captures](037-pr3-review-closure.md)

## Inputs and integration

| Input | Revision or SHA-256 |
|---|---|
| Accepted repository baseline, PR #2 merge | `24f11fee7ac1561dfcc9a9e8e2d3ca45d15a67d0` |
| Arti | `1feb307b60d84e6e87d5477728d2465b785e2f42` |
| ESP-IDF 6.1.1 | `051e4c4eb20346e043cdd47bc388fde75ff8af63` |
| Rust nightly-2026-10-19 / ESP GCC | `b6eeb93c992027a03e1fd120b6652546396b142c` / 15.2.0, esp-15.2.0_20251204 |
| Verified smaller SQLite prepared tree, 2,130 files | `a66ac608044e8913655ac79f0331f04234215cc1690c8ff776da525bbf3fec62` |
| Independently prepared final tree, 2,136 files | `6ec68d380cdf4fb38da3f436440f33647e5028ded773e087a9d82e7e6de9dbbb` |
| Cargo.lock, both target and host | `14752d11b6ac9192c574f2ad666e5d10bbc6ac517dd50e4e78dbe5bdd48c5729` |
| Shared target Rust archive | `79b7a72f2460c43d78ae9471327394bbfba60e29afd9e75b29306e39a0d482b9` |
| Generated sdkconfig | `a1f7103be15eafc16d7a2b804ef1508701b412f06f62996c1fefd729a83d659c` |

The dedicated overlay applies after the verified platform, storage, device, resources, Waveshare and smaller SQLite inputs. It uses the #033 16 KiB configuration with PSRAM-preferred NVS bookkeeping enabled. The published prepare/build entry points also completed in a fresh short-path lab. Both reproduced apps measured 2,301,072 bytes. The sdkconfig, partition table and Rust archive matched the hardware-build inputs byte for byte. The installed ELF identities below identify the measured links. The original hardware-build tree digest was `82b6be68cfd8bc092142cdfc40383e70a8ecebd8f9d5d133d640ead332437897`. The final tree normalizes one line ending and extends host-only failure and serialized-length checks. The new host feature selects existing runtime and state features. The synthetic directory remains a dev-dependency. [Overlay digests](../../experiments/arti-p4-state/manifest.json) · [SQLite revisions and measurements](031-sqlite-footprint-results.md)

In the new tree, `arti-client/src/client.rs:1035,1089,1173–1176` connects `TorClient::create_device_offline` to `DurableStateMgr::open_existing` and exclusive acquisition. The target probe borrows that client's actual manager. SQLite still uses the private, disposable memory VFS and its 1,572,864-byte memsys5 arena. The ESP entropy setup, hardware stack guard, FreeRTOS canary and timer-only runtime remain in use. Bootstrap, stream, DNS and reverse DNS calls were rejected, followed by two positive provider denials on each boot. [Constructor patch](../../experiments/arti-p4-state/state.patch)

## Pinned upstream contract

Paths below are relative to the prepared Arti tree's `crates/` directory. Line numbers for upstream behavior refer to the accepted prepared input.

| Path and lines | Behavior verified in source |
|---|---|
| `tor-persist/src/lib.rs:97–137`, `src/handle.rs:12–23,61–72` | Generic Serde load/store, nonblocking claim, unlock and typed handles. The handle owns its manager and key and delegates operations. |
| `tor-guardmgr/src/lib.rs:295–310,332–346` | The manager opens a typed handle for `guards`. A successful absent key yields default Guard sets. A load error propagates. |
| `tor-guardmgr/src/lib.rs:471–501` | Store serializes the manager's actual Guard sets. Read-only reload replaces them when present. Owner upgrade loads the state and defaults on absence. |
| `tor-guardmgr/src/sample.rs:293–308,1018–1036`, `guard.rs:239`, `lib.rs:301` | Sample and confirmed order are persisted. Flattened unknown fields survive at set, sample and Guard levels. In this overlay those maps use sorted keys for repeatable output. |
| `tor-circmgr/src/lib.rs:147,439,508,816–864,1064,1140–1152` | Circuit timeout handle uses `circuit_timeouts`. The scheduled owner upgrade, flush or reload can log an error and break out of the updater. The normal interval is 60 seconds. Drop attempts a final flush. |
| `tor-circmgr/src/build.rs:434–463`, `timeouts/estimator.rs:33–60,118–127,147–165` | An owner saves available timeout state and then Guard state. These are separate Arti stores. A timeout load error can select a read-only estimator. Reload can also absorb a load error. Storage health must reach the lifecycle independently. |

## Storage format and failure contract

The dedicated partition is `tor_state`, NVS namespace `arti`, key `snapshot`. Binary partition-table entries and their MD5 were verified before flashing. Default NVS occupies `0x9000–0xefff`, PHY `0xf000–0xffff`, factory `0x10000–0x40ffff` and Tor state `0x810000–0x84ffff`. Bootloader and partition table start at `0x2000` and `0x8000`. The proposed 256 KiB range at `0x410000` contained pre-existing bytes. The next checked range at `0x450000` also failed blank verification. The chosen 64-sector range passed byte-for-byte blank verification before provisioning. All changes apply to the laboratory image.

The 23-byte header contains the 16-byte identity `ARTI | 0x01 | tor_state | 0x00 0x00`, a little-endian 16-bit record count, a little-endian 32-bit aggregate size and a Guard-written flag. Each record contains an 8-bit key length, a little-endian 16-bit value length, the original ASCII key and the opaque serialized bytes. A trailing little-endian IEEE CRC-32 covers the header and records. Strict key order rejects duplicates. Validation checks the count, identities, exact consumption, size limits and agreement between the Guard flag and the key set. The Serde adapter checks JSON on recovery. Typed loads detect incompatible Arti state. The format has no delete operation.

| Bound | Bytes or count |
|---|---:|
| Key / one serialized object | 64 / 16,384 bytes |
| Aggregate committed key and value bytes / keys | 65,536 bytes / 64 |
| Complete envelope including all framing | 65,755 bytes |
| Per-store serialization buffer | at most 16,384 bytes |
| Committed, replacement, readback and one serialization buffer at their bounds | 213,649 requested bytes |

Snapshot and readback vectors use fallible, length-checked reservations. Serialization grows in bounded steps. A load copies at most one object's bytes outside the lock. The table covers adapter byte buffers per operation. Caller-owned values, Arti's serializer and deserializer objects, concurrent serialization, vector metadata, allocator rounding and driver allocations add costs. The host Guard sample fit the original limits. Production capacity and upper bounds on caller allocations require representative live workloads.

Independent opens share a physical-namespace registry. Clones and typed handles retain a writer capability. The adapter checks the owner before serializing and rechecks both the owner and its acquisition epoch under the mutex before publication. Identical encoded replacements skip the driver. On a change, the mutex protects staging, synchronous set/commit, exact-size readback and RAM publication. Every provision/store success reflects completion of that sequence or previously verified identical bytes.

At IDF's `components/nvs_flash/src/nvs_api.cpp:495,519` and `nvs_handle_simple.cpp:44,109`, set initiates the blob update and commit currently performs no further flash write. `nvs_storage.cpp:273–353,503,561` writes chunks and the index and can fail removing the old value. `include/nvs.h:36` explicitly allows completion during reinitialization after `ESP_ERR_NVS_REMOVE_FAILED`. The adapter calls commit and treats any error after entering NVS set, and any commit or readback failure, as uncertain. The host model separately exercises a positively identified pre-mutation refusal. [NVS bridge](../../experiments/arti-p4-state/files/p4-image/main/state_nvs.c) · [Durable manager](../../experiments/arti-p4-state/files/crates/tor-persist/src/device/durable.rs)

Pre-mutation validation, capacity, serialization and ownership rejections preserve healthy readers. An uncertain completion or detected typed corruption latches the domain. Loads, stores and fresh claims fail, including through independent handles. All sessions must close. Explicit reopen remounts the partition and validates the bytes before sharing a new domain. It can recover a complete old or new snapshot. A torn snapshot fails validation. Cold open requires the existing NVS namespace and blob. Explicit provisioning refuses an existing blob. Neither path calls a partition erase or falls back to RAM. Within a validated provisioned snapshot a never-written optional key may be absent.

## Host verification

- All eight `tor-persist` device tests passed. They cover owner and clone lifetimes, simultaneous claims, reentrant serialization and ownership transfer including transfer back, key/object/aggregate/count bounds, unchanged writes, truncation at every offset, duplicate keys, incompatible identity/version, checksum failure and inconsistent lengths or Guard flag.
- The adapter fault model injects a refusal before mutation, an ambiguous set leaving old bytes, an ambiguous set leaving complete new bytes, torn bytes, commit failure, wrong readback length, readback error and mismatched readback. Recovery reads a fresh manager from the surviving bytes. A second key checks for mixed publication. The host file medium runs sequential processes. This model does not simulate NVS pages or flash electronics.
- The real Guard test used the synthetic upstream directory, default sampling parameters and the timer-only offline runtime. It awaited usability and drained the status queue after reporting success. The ten-member sample serialized to **3,085 bytes**. Separate writer, reader and malformed-state processes exercised actual Guard persistence. The reader compared both selected identities and the entire state including unknown fields at all three levels after a second Guard-manager store. A valid envelope with an incompatible Guard value produced `GuardMgrError::State`. An independent handle kept that failure latched after the original manager dropped. Truncation then prevented open and reprovision. [Guard restart test](../../experiments/arti-p4-state/files/crates/tor-guardmgr/src/durable_restart.rs)
- Both constructor/cache ownership and hosted-policy rejection tests passed. Construction rejected absent storage and a second writer. The P4 compile-fail regression returned the expected E0061 for a caller attempting to pass a hosted Unix identity policy.

The pinned ESP-IDF Linux host suite linked the actual NVS implementation and passed **83 assertions across six selected cases**. They exercise oversized multi-page refusal, multi-page replacement, orphan cleanup on initialization, recovery with both old-format and updated blob entries on the same or different pages, and recovery after a failed data write. The two simulated power-off cases construct interrupted on-flash states. The target hardware run exercised current-format blob replacement and reclamation. Neither experiment supplies a physical brownout result. [Emulator reproduction and precise filters](../../experiments/arti-p4-state/README.md#pinned-nvs-emulator)

## Hardware identity and reset proof

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| Writer app | 2,301,072 | `d31e9788e616c51c297d8870e9e4371ab52247b259495c29e8bba09db51bfa8c` |
| Writer ELF | 10,131,252 | `f76f442cfe5afda08679632ebbed0af0e02c4d92254e6e1a6c8a5688d3228fc1` |
| Installed reader app | 2,301,072 | `2a00049561fe4a3a338ec47c505aee047fd6f7836af068404e4920bf2330ad9d` |
| Installed reader ELF | 10,131,252 | `57e49f4547fbde65e8216a1ceb85476b567566063b94af2203dd2c7dfd2f1744` |
| Shared bootloader | 23,376 | `070bbeaf41149ca6c37fa308dcfecfeeff6ce8a22780aecaf5eef02e60b218d2` |
| Shared partition table | 3,072 | `26b9edbae5deea7ae21283c0b520267dc11438f66430fcde110b9858812cee62` |
| Writer raw reset capture | 7,624 | `3d1f76fab81f88b47d22cc59a129246f27bd6e11148fa000f01e2b096ecfbda5` |
| Reader raw reset capture | 7,029 | `6ec6dc7354cf99fb05640df94f46946c8030e0757f4679ebfb795ab8061d54b5` |

Both installs identified ESP32-P4 v1.3 and 32 MiB flash on COM8. All three initial image writes verified. The second install verified the partition table and wrote only the application. Each hard reset yielded one ROM banner, the expected ELF identity, 32 MiB PSRAM, two cores at 360 MHz and a PASS verdict with zero allocation failures. Separate file-only replay processes accepted both original streams.

The writer generated a fresh synthetic four-word record using hardware randomness and linked the second Arti record to it. Four large JSON strings brought the committed data above 65,400 bytes. Twelve alternating near-limit replacements wrote roughly three times the partition capacity in new snapshot bytes, in addition to the four fill stores. A final identical replacement issued zero writes. The reader recovered both related values and all four strings and emitted the same fingerprint, with no provisioning, random reseeding or NVS set. The final NVS statistics on both boots were 2,066 used and 5,998 free entries. This supports 256 KiB for the measured lab workload. The P4 test exercises real NVS and the durable offline client with synthetic records. The semantic Guard fixture runs on the host. [Writer measurements](../../experiments/arti-p4-state/evidence/writer.jsonl) · [Reader measurements](../../experiments/arti-p4-state/evidence/reader.jsonl)

The zero count refers to calls through `state_set()` to `nvs_set_blob()`. Internal NVS flash activity during initialization or recovery was not instrumented; this counter does not establish a physically write-free mount.

## Resource and timing deltas

| Metric, bytes | #033 | #035 reader | Change |
|---|---:|---:|---:|
| App | 2,277,248 | 2,301,072 | +23,824 |
| Flash text | 1,909,984 | 1,930,336 | +20,352 |
| Flash read-only data | 263,704 | 264,744 | +1,040 |
| Internal IRAM text | 74,288 | 76,510 | +2,222 |
| Internal DRAM data / BSS | 28,394 / 11,848 | 28,610 / 11,888 | +216 / +40 |
| Internal free before runtime | 413,436 | 410,972 | −2,464 |
| PSRAM free before runtime | 31,375,812 | 31,354,308 | −21,504 |

The link map attributes 17,280 bytes to `libnvs_flash.a`, including 17,000 bytes of flash code. Both images still use 30 instruction and five read-only mapping pages. The image delta includes the changed probe workload. Whole-run deltas against #033's eleven SQLite cycles would measure different operations.

| Measured interval | Writer | Reader |
|---|---:|---:|
| Mount and validate existing snapshot | 41,931 µs (empty) | 69,370 µs (near limit) |
| Construct client after mount | 20,783 µs | 20,960 µs |
| Two small stores | 11,469 µs | — |
| Four fill stores and twelve replacements | 11,884,036 µs | — |
| Slowest measured replacement | 949,991 µs | — |
| Load and verify six records after construction | 2,836 µs | 3,206 µs |
| Set calls including explicit provisioning | 19 | 0 |

Immediately before provision/open, both boots had 401,664 internal and 29,777,240 PSRAM bytes free with the SQLite arena installed. After mounting the empty snapshot the writer had 400,704 and 29,771,220 free. After mounting the near-limit snapshot the reader had 400,736 and 29,703,436 free. These measurements include NVS bookkeeping, the mounted snapshot and adapter/runtime objects. NVS prefers PSRAM for its page cache and hash lists. The firmware does not trace every driver allocation individually. All 16 large set buffers were positively identified as external RAM. Rust allocation requests of at least 1,024 bytes use PSRAM. At the twelfth replacement, just before set, PSRAM free was 29,539,580 and its regional lifetime low-water sum was 29,488,800. Both main-task low-water stack measurements ended at 8,820 bytes free, and the worker timer had 2,828 bytes free. The final task count returned to six.

## Limits and next integration

Flash contents are readable. CRC-32 detects inconsistency without authenticating the writer. Restoring an older complete snapshot, including a valid first-provisioned snapshot, bypasses history checks. A fully erased partition requires an independent provisioning policy to distinguish state loss from first use. Controlled physical power interruption was unperformed. The board measurements cover normal reset, sustained replacement and readback.

Before live network activation the integration must establish ownership, reconstruct and validate the actual Guard manager, and durably commit its initial Guard state at the required point before any traffic that depends on that selection. It must observe storage health directly, block readiness on failed persistence and suspend traffic on later uncertainty until explicit validated recovery. Upstream periodic flush and drop cannot implement those lifecycle gates. Trusted time, online entropy integration, networking and phone resource acceptance are separate milestones.

The verified local evidence archive is `D:/st35ev/035-durable-state-evidence.zip`, 14,099,989 bytes, SHA-256 `f2d1d7a13a292175cee340a3780ca4f531deb2f63ca049c2378f409a1c9e7e56`. All 71 payloads were read back against the enclosed SHA-256 manifest. It contains both images and ELFs, maps, driver and build provenance, board identification, flash verification, raw UART, both replay results and host checks. Five negative replay controls rejected a changed fingerprint, write count, final status, reset boundary and ELF identity.

The #033 recovery archive remains at `D:/sq33-com8-run01/033-com8-sqlite-pass.zip`, verified SHA-256 `9115d4e8a6bab7d937e25e53604eb49c365806e6ed3e29cd50530f4e577988e6`. It retains the original app, ELF, bootloader, partition table, configuration and hardware evidence. [Original recovery report](033-sqlite-hardware-results.md)
