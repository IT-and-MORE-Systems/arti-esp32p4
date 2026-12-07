# Engineering Communication #043

## Client-owned persistence and concurrent offline operations

**Review candidate, 7 December 2026.** The offline client ran six simultaneous Guard operations on the Waveshare ESP32-P4. Across two boots, all 24 cancellations overlapped real near-limit NVS sets. The longest interval from planned cancellation to waiter completion was **19.581 ms** against the 500 ms target. The five siblings delivered data during every held write, and a replacement reused the freed capacity. COM8 holds the ordinary image at Guard laboratory revision 36. [Assignment](042-client-state-runtime-assignment.md) · [Ordinary replay](../../experiments/arti-p4-session/evidence/ordinary-verdict.json) · [Migration replay](../../experiments/arti-p4-session/evidence/migrate-verdict.json)

## Ownership and executed call sites

The constructor opens and acquires the durable owner on its startup caller, then creates the private SQLite directory cache. The client session loads the real `ParetoTimeoutState` and `GuardSets` under that ownership. `GuardMgr::new_offline` starts Arti's status and periodic Guard housekeeping with an empty fallback list. The session binds its coordinator to the acquired namespace before starting its persistence maintenance task or returning the client. A failed typed load fails construction. The host and P4 workloads obtain selection, maintenance, observation and shutdown through `TorClient::session()`. [Client session](../../experiments/arti-p4-session/files/crates/arti-client/src/session.rs) · [Constructor and component changes](../../experiments/arti-p4-session/session.patch)

| Path in pinned Arti or the port | Execution in #043 |
|---|---|
| Offline constructor, `Inner::Offline`, Guard status daemon, Guard maintenance and `select_guard_locked` | Host and P4. A real sample, monitor and upstream usability decision accompany each selection. |
| Owning Pareto estimator, `note_hop_completed`, `build_state`, typed load and final capture | Host and P4. The estimator records synthetic third-hop delays. Host also verifies the reloaded histogram after restart. |
| Client maintenance task | The single Tokio worker accepts bounded triggers and has a 60-second periodic branch. Host ran the autonomous timer through a paused changed write. Both target boots used triggers on the same task. |
| Hosted `CircMgrInner::update_persistent_state` → `store_persistent_state` → `TunnelBuilder::save_state` | Source inspection and compilation. The pinned periodic caller handles owner acquisition, reload and synchronous saving. The builder stores timeout state and then Guard state. `CircMgrInner::drop` is the final synchronous caller. |
| Port's `RunningInner::new` and `CircMgr::from_client_session` | Compiled only. The constructor passes the client's GuardMgr and exact shared estimator. A client-managed CircMgr skips the second storage schedule and its synchronous drop flush. The client coordinator retains both duties. |
| Real channel, circuit and stream construction | Deferred. Both boots refused bootstrap, connect and DNS and passed TCP/UDP denial controls. Live Tor, socket/TLS shutdown, transport READY and SMP stream isolation require later integration. |

The selected operational keys are `guards` and `circuit_timeouts`. The padding keys belong to the fixture. The synthetic Guard uses the same artificial identities as #039, a TEST-NET address `192.0.2.1:9001` and the explicit lab clock 2026-01-02 UTC. Monotonic time and timers run normally. The target loads this one-member sample and performs real Arti data-Guard selections. The host runs the one-member fixture plus the historical synthetic-directory sampling and restart regressions. Real entropy integration, the time-trust policy and live bootstrap remain open. [Selection adapter](../../experiments/arti-p4-session/files/crates/tor-guardmgr/src/session.rs) · [Probe](../../experiments/arti-p4-session/files/p4-runtime-probe/src/restart.rs)

## Write ordering, cancellation and shutdown

Each component captures bounded owned bytes and stamps them under its own lock. It releases that lock before submitting the command. The storage worker applies each key to the latest committed envelope under the namespace lock. A changed value completes after set, commit and readback verification. Equal bytes can reuse the verified envelope. Direct writes to either managed key and explicit owner unlock are rejected while the coordinator owns the namespace. Startup loads and the explicit fixture migration run on the startup caller. Final capture and flush run on the physical worker. [Storage implementation](../../experiments/arti-p4-session/files/crates/tor-persist/src/device/durable/session.rs)

The registry has eight slots, one selection reservation and checked operation generations. Capture stamps are checked separately, bound to the coordinator and ordered per key. One writer accepts two queued jobs behind an executing job. Four serialization permits cap candidate storage at 64 KiB, with 16 KiB per object. The staged envelope, retained committed envelope and readback buffer have their separate inherited envelope bounds. The single maintenance sender permits two queued triggers in addition to the task's current command. Saturation returns `WouldBlock`. A refused selection abandons its monitor and requires an explicit new selection. An unanswered or retired trigger reports an error. The periodic task can retry on its next interval.

Identical in-flight Guard bytes can serve another selection. Each operation has its own generation, sample and Guard identity and consumes its receipt once. The registry retains admitted lifetimes through cancellation, drop, owner retirement or domain failure. A superseding Guard submission withdraws affected unconsumed proofs with an atomic transition before the replacement worker can enter I/O. Receipt consumption races on that same phase. An admitted operation survives ordinary membership changes. Arti's normal expiration and pending-request handling continue. The host exercised expiration without resurrecting the Guard.

Cancellation handles refer to the original cell through slot reuse. The unique operation consumer borrows it mutably while awaiting checkpoint, usability or application I/O. Its final phase check orders successful result publication against cancellation. Dropping an unattempted monitor reports abandonment. Once `succeeded()` consumes the monitor, a refused usability result only closes the local operation. Every accepted physical command drains even when its waiter disappears. The worker releases completed payload and dependency metadata. Status handles carry memory-only observations of their original domain.

Closing retires admissions, revokes operations and closes the worker input without acquiring the Guard or namespace lock. Uncaptured notifications can be refused, and final capture takes the components' current state. After accepted commands complete, the worker enters Draining and flushes both keys. A single per-session cleanup thread holds an owner clone through the physical thread join. It then releases the namespace binding and publishes Closed. Dropping the sole drain receiver does not affect that sequence. An uncertain physical result immediately latches the original domain and retires its operations. Explicit close or last-client drop closes the input after such a failure. A fresh mount requires the old namespace to become quiescent.

## Host acceptance

Seventeen top-level regression and acceptance tests passed, including eleven device-storage tests. The focused run filled the eight-slot registry and both physical queue positions. It checked a shared paused checkpoint, release and slot reuse, per-key ordering, a timeout round trip through the owning estimator, unchanged unrelated data, revocation of pending, ready and active operations, dropped drain waiters, and last-client drop on Tokio during held I/O. The controlled usability test polled a real pending `GuardUsable` receiver, made success and cancellation observable before the next poll and counted the monitor reports. The independent capture-order test forced an older Guard capture and a non-Guard capture to cross a newer Guard commit. The natural 60-second maintenance timer also passed the heartbeat test. [Focused test](../../experiments/arti-p4-session/files/p4-runtime-probe/tests/session.rs) · [Test summary](../../experiments/arti-p4-session/evidence/host-summary.txt) · [Complete logs](../../experiments/arti-p4-session/evidence/043-host-results.zip)

A separate prepared copy substituted `futures::executor::block_on` for the asynchronous maintenance completion wait. The external watchdog released the medium after 500 ms. The unchanged assertion failed with `maintenance blocked the Tokio heartbeat`. The control driver verified the expected failure and restored the source. [Host driver](../../experiments/arti-p4-session/test_host.py)

## Waveshare measurements

Both runs kept the early-revision 360 MHz dual-core profile, 32 MiB flash and PSRAM, the smaller SQLite library, its 1,572,864-byte external arena, the 16 KiB main stack and both stack guards. Six admitted operations used the same sampled Guard. Each trial alternated a changed Guard fixture revision with a real typed timeout update. The near-limit physical cost came from separate synthetic padding records. The before/after progress counters count successful deliveries of the sibling generation through a capacity-one in-memory channel. Each boot recorded 180 sibling deliveries, with all five siblings making progress after cancellation and before set exit in every trial.

| Measurement | Migration | Ordinary |
|---|---:|---:|
| Changed Guard / timeout trials | 6 / 6 | 6 / 6 |
| Real set overlaps / missed | 12 / 0 | 12 / 0 |
| Bytes in measured NVS sets | 64,566–64,690 | 64,690 |
| Maximum set duration, µs | 873,307 | 885,810 |
| Maximum requester lateness, µs | 18,212 | 19,570 |
| Maximum cancel call / call-to-waiter, µs | 3 / 14 | 3 / 15 |
| Maximum planned-due-to-waiter, µs | 18,226 | 19,581 |
| Maximum heartbeat gap / status query, µs | 43,659 / 7 | 45,779 / 7 |
| Peak slots / outstanding physical jobs / serialized capacity, bytes | 6 / 1 / 512 | 6 / 1 / 512 |
| Physical set calls / external set buffers, whole boot | 16 / 16 | 12 / 12 |
| Final flush and drain observation, µs | 31,266 | 31,221 |
| Final Guard laboratory revision | 30 | 36 |

Each UART record includes set entry/exit, due, call, return, waiter completion, observed physical completion, revoked and replacement generations, sibling IDs, delivery counts, heartbeat timestamps and task resources. The firmware emits each row after the measurement interval. Independent replay used images extracted from the published archive. Both replays reproduced the same records and verdicts byte-for-byte. Seven mutation controls rejected collateral cancellation, stale or missing replacements, falsified heartbeat/progress, requester timing and overlap. [Migration UART](../../experiments/arti-p4-session/evidence/migrate.raw) · [Ordinary UART](../../experiments/arti-p4-session/evidence/ordinary.raw) · [Replay controls](../../experiments/arti-p4-session/evidence/replay-controls.txt)

The writer ran on core 0 at priority 3 with a 16 KiB internal stack. Its minimum measured free stack was 14,440 bytes. The one Tokio worker used 24 KiB on core 1 and retained at least 19,808 bytes at the trial samples. The 8 KiB cleanup thread ran on core 1 at priority 5 and retained 7,340 bytes after join. Main retained 6,436 bytes. The ordinary boot observed at least 335,424 free internal bytes and 29,115,128 free PSRAM bytes in the writer samples. Whole-boot minima were 331,356 and 29,112,884 bytes. Both boots reported zero allocator failures and zero SQLite exhaustion events. Task counts were 6 at entry, 9 with the session, 7 after drain and 6 after runtime cleanup.

| Ordinary-image comparison | #039 | #043 | Change |
|---|---:|---:|---:|
| Application bytes | 2,478,800 | 2,753,344 | +274,544 |
| Free internal bytes at phase 31 | 376,048 | 338,408 | −37,640 |
| Free PSRAM bytes at phase 31 | 29,525,772 | 29,247,240 | −278,532 |
| Tasks at phase 31 | 8 | 9 | +1 |
| Main free stack at final phase, bytes | 7,220 | 6,436 | −784 |

## Installed state and reproducibility

Before migration, COM8 identified as Waveshare ESP32-P4 v1.3 with 32 MiB flash. The partition table and the #039 ordinary app verified against the device. A private read of 262,144 bytes at `0x810000` verified against flash, SHA-256 `3dcde9d3ddafdda7d3908c6e4935f682069aa60dd582d192a0dce29695e0950b`. The migration reopened existing state, reduced the `pad3` string from 15,900 to 15,000 bytes and supplied the Guard address. Both installations wrote only the factory app at `0x10000`. The final ordinary boot opened the migrated fixture. Recovery inputs and the private dump location are in the hardware handoff. [Hardware handoff](../../HARDWARE.md) · [#039 recovery chain](039-guard-commit-results.md)

| Matched image | Application SHA-256 | ELF SHA-256 |
|---|---|---|
| Migration | `99ab54284ea38125d3c2cd2c4894398b733de96e0deb5d2749e4d87ddc62582d` | `0da9ca60dd00d7077879c007fd3b326d3e6cfce4bdd34c9cae18d8b5ab09c9cc` |
| Ordinary, installed | `dacbd175fd9b85941b6469a9736970177f2f118550a928cf027521f752480cb3` | `09dc2eb48cf1d928602c1aba9f824022ef5b9531508d30198f11865bd304eab1` |

Implementation commit `0547acee6793a5025327958755cd2e536030ad35` descends from the accepted PR #4 merge `2b8042ccaa097bfc343b566c94b8bb7b2dc144ca`. The toolchain uses nightly-2026-10-19, Arti `1feb307b60d84e6e87d5477728d2465b785e2f42` and ESP-IDF 6.1.1 at `051e4c4eb20346e043cdd47bc388fde75ff8af63`. Preparation independently reproduced all 2,145 inputs with SHA-256 `f6dde6bc002cc53493f1a445f667a7ed140ef521e0d82cbae6fd5994acf0cf77`. The final host-test expansion reproduced the same target Rust archive used for the measured images, SHA-256 `e805a3a5eacdb0ba7d79be3ae9803c44d0a96e524aa512adc79fd68e521b7219`. The image archive includes both ELFs, applications, maps, section sizes, bootloaders, partition tables, flasher arguments and sdkconfigs. [Input and tooling hashes](../../experiments/arti-p4-session/evidence/inputs.json) · [Image hashes](../../experiments/arti-p4-session/evidence/images.json) · [Matched artifacts](../../experiments/arti-p4-session/evidence/043-target-artifacts.zip) · [Reproduction commands](../../experiments/arti-p4-session/README.md)
