# Engineering Communication #039

## COM8 result

Both boots passed. All 24 cancellation calls occurred inside a changed near-limit NVS set on the Waveshare ESP32-P4 v1.3. The maximum time from planned cancellation to the activation waiter returning was **23,351 µs** against the 500,000 µs budget. Maximum call-to-waiter latency was **39 µs**. Across both boots, each of the 24 writes finished successfully after the request was cancelled. The gate refused every late attempt. The board now runs the ordinary open-existing image. Real network providers remain disabled.

| Measurement | Initializer | Ordinary boot |
|---|---:|---:|
| Longest NVS set | 873,414 µs | 882,918 µs |
| Longest cancellation call | 4 µs | 4 µs |
| Longest call-to-waiter completion | 39 µs | 39 µs |
| Greatest requester lateness | 23,313 µs | 17,407 µs |
| Longest planned-due-to-waiter completion | 23,351 µs | 17,442 µs |
| Slowest memory-only status query | 1 µs | 1 µs |
| Changed writes / overlap misses | 12 / 0 | 12 / 0 |

The cancellation call itself took only a few microseconds. Most of the end-to-end delay occurred before the requester ran. Its timer first observes set entry, then waits for the remaining delay on the single Tokio worker. FreeRTOS runs at 100 Hz. The timestamps measure the combined timer and scheduling delay. They do not isolate cache-disable intervals. The raw rows retain every trial, including scheduling lateness derivable as call minus due. No trials were discarded.

[Initializer raw UART](../../experiments/arti-p4-gate/evidence/initialize.raw) · [Ordinary raw UART](../../experiments/arti-p4-gate/evidence/ordinary.raw) · [Initializer records](../../experiments/arti-p4-gate/evidence/initialize.jsonl) · [Ordinary records](../../experiments/arti-p4-gate/evidence/ordinary.jsonl)

## Admission and persistence

The accepted base is the PR #3 merge `acd12f457f47af4312d04beba353f182f8d6be9f`. The upstream pin is `1feb307b60d84e6e87d5477728d2465b785e2f42`. The following locations refer to the prepared #035 input before this overlay.

| Source in the pinned tree | Behavior used here |
|---|---|
| `tor-guardmgr/src/lib.rs:341`, `:471` | Opens the typed `guards` handle. The original flush calls its synchronous store while holding the inner mutex. |
| `tor-guardmgr/src/lib.rs:598-661` | Selects through `select_guard_with_expand`, creates the usability future and monitor, installs the pending request and records the attempt in the sample. |
| `tor-guardmgr/src/pending.rs:146,179,238`, `lib.rs:1262` | The default monitor status and explicit abandonment both reach the abandoned-attempt branch. Arti clears the pending attempt and leaves the relay unconfirmed. |
| `tor-guardmgr/src/sample.rs:293-308,1018-1036` | Serializes members in sample order, confirmed identities in their order, and retained unknown fields. |
| `tor-circmgr/src/build.rs:441`, `lib.rs:840,1064,1142` | The periodic updater and final flush call Guard persistence after separately handling circuit timeouts. |
| `tor-circmgr/src/path.rs:425`, `path/dirpath.rs:35` | Guard selection precedes path use. Future online integration must gate the corresponding Guard-dependent channel or circuit attempt. Directory acquisition using a fallback can precede Guard selection. |

`GuardMgr::new_checkpointed` binds a validated durable owner and its worker before returning the manager. `checkpoint_selection` runs the existing selection, verifies the full identity in the chosen sample, stamps the capture, and serializes the actual sets under the Guard lock. Bounded submission returns an activation, and the worker performs set, commit and exact readback after capture. A byte-identical staged envelope reuses verified storage. A maintenance flush uses the same revision path and waits for actual completion outside the Guard lock. Raw `guards` stores fail the final ownership check while the gate is bound. Other keys keep the original synchronous contract. A bound manager already owns its state. It refuses read-only reload and checks its lease on owner upgrade.

The receipt is specific to one gate allocation, one checked capture revision and the full selected identity in the sample. A fresh gate requires an acquired namespace owner. Each allocation has distinct identity, including across remounts where the namespace epoch starts over. The private revision ticket holds a weak reference to that allocation. Submission checks its origin and monotonic order. The worker checks the owner, lease identity, request state and high-water revision under the namespace mutex before touching durable bytes. Each accepted successor revokes the previous request, including an active attempt. A full queue returns `WouldBlock`. Exhaustion refuses a further revision. A different selection cannot consume a receipt, and each receipt admits at most once.

The compare-and-exchange from ready to active admits the counted attempt. Only then does the adapter report synthetic success and await `GuardUsable` for traffic eligibility. Local refusal, cancellation or dropping a pending activation abandons the monitor. The status observer retains only two shared atomic flags. It performs two loads without allocation, serialization, either storage or GuardMgr lock, or NVS. Unlock retires the gate. A typed corruption or uncertain media result latches mount failure and revokes its current request. Active operations have a separate revocation future.

One configured persistence thread accepts one active and one queued job. The producer uses bounded serialization, at most 16,384 bytes per candidate and two outstanding payloads. Control bookkeeping has its own short critical sections. Neither the source lock nor the control lock covers flash I/O. Cancellation atomically invalidates the request and wakes the activation and active-operation waiters. The worker skips cancelled jobs before entering I/O. Once started, it owns its buffers and writer through completion. Its separate completion channel reports the physical outcome, including late failure after cancellation. Dropping the gate retires it, closes the queue and joins the worker. Recovery requires quiescence and closure of all sessions. The fast observer can survive this sequence. [Admission component](../../experiments/arti-p4-gate/files/crates/tor-persist/src/device/durable/gate.rs) · [GuardMgr integration](../../experiments/arti-p4-gate/files/crates/tor-guardmgr/src/checkpoint.rs)

## Host evidence

The first-use child process acquired a fresh provisioned store, wrote an unrelated timeout value, and selected from the full pinned synthetic directory using upstream defaults. A file-medium breakpoint held commit under the namespace mutex. The test deliberately acquired the GuardMgr mutex at the same time and completed the activation's cancellation before releasing either lock. It observed zero attempts, one processed abandonment and an empty confirmed list. A subsequent current checkpoint admitted the intended identity once, got a positive usability decision and preserved its confirmation on flush.

Additional cases held readback, filled the single queue slot, rejected a third submission, cancelled the queued job, and checked which revision actually survived. Other cases rejected an old capture before overwrite, a raw bypass store, an empty sample, a different identity, a reused receipt and an old-domain revision. Set, commit and readback faults denied admission. A set failure after cancellation remained visible after the waiter returned. Ownership transferred away and back. Old observers and receipts remained alive through successful validated recovery. Unknown fields at the set, sample and member levels survived the durable round trip. The existing real Guard restart and malformed-record tests also passed.

The final run passed all ten `tor-persist` device tests, the first-use race test, the separate-process Guard restart suite, and both constructor/hosted-policy cases. The target compile-fail check rejected a hosted Unix identity with E0061. Ten synthetic #037 validator regressions passed. [Focused race harness](../../experiments/arti-p4-gate/files/crates/tor-guardmgr/src/checkpoint/tests.rs)

## Hardware fixture and timing method

The one-time initializer installs a single default Guard with artificial Ed25519 and RSA identities, an empty address list, a fixed addition time and an empty confirmed list. Four independent padding strings total 64,920 characters. The ordinary firmware opens existing state and deserializes the Guard record using the pinned `GuardSets` type. It verifies all four padding records before mounting the gate. Each boot first admits one counted attempt against byte-identical coverage, checking that the set counter stays unchanged. Each trial advances a retained laboratory revision field while preserving the Guard. The 12 changed near-limit replacements per boot exceed the 256 KiB partition's capacity several times. The actual selection algorithm and monitor are exercised by the host. The hardware exercises the same admission component, actual NVS driver and timer-only runtime.

The worker brackets the real `nvs_set_blob` call with the ESP microsecond timer. The reference deadline is 30,000 µs after entry. The requester runs on the one Tokio worker, and the waiting activation runs as a separate task there. It timestamps completion immediately after the real request future returns. Both use the same clock as the flash worker. The measurement tasks keep timing data in RAM. Main emits each row after completion and quiescence. Each row carries the trial, request generation, durable revision, enter/exit, due, call/return, waiter completion, terminal states, sink count and resource observations. One factory boot and its first owner define the domain for each stream. [Device workload](../../experiments/arti-p4-gate/files/p4-runtime-probe/src/restart.rs) · [NVS instrumentation](../../experiments/arti-p4-gate/files/p4-image/main/gate_timing.c)

## Worker and resource measurements

The persistence pthread requests a 16,384-byte internal stack, priority 3 and core 0. The creating task restores its own pthread settings after spawning. Every measured set recorded the effective core, priority, stack placement, stack high-water mark and free heap on the persistence thread. The Tokio timer phase ran on core 1. Main retained its 16 KiB stack, hardware guard and FreeRTOS canary.

| Metric | Initializer | Ordinary boot |
|---|---:|---:|
| Worker core / priority | 0 / 3 | 0 / 3 |
| Minimum measured worker stack margin, bytes | 14,576 | 14,576 |
| Main stack margin at final phase, bytes | 7,220 | 7,220 |
| Timer task stack margin at timer phase, bytes | 2,796 | 2,796 |
| Minimum internal heap free at set exit, bytes | 374,276 | 374,276 |
| Minimum PSRAM free at set exit, bytes | 29,393,664 | 29,393,664 |
| Internal / PSRAM regional lifetime low-water sum, bytes | 371,812 / 29,307,968 | 371,812 / 29,361,916 |
| Internal / PSRAM free before runtime, bytes | 410,924 / 31,176,644 | 410,924 / 31,176,644 |
| Peak outstanding jobs / serialized payload capacity, bytes | 1 / 512 | 1 / 512 |
| Worker retirement and join, µs | 312 | 309 |
| Tasks before runtime / with worker / after join / after runtime | 6 / 8 / 7 / 6 | 6 / 8 / 7 / 6 |
| NVS sets / external set buffers | 18 / 16 | 12 / 12 |

The producer permits two 16 KiB serialized payloads. The hardware submitted one job at a time and the host reached two. Namespace staging and readback use the existing bounded envelope buffers in addition to the job payload. The SQLite arena stayed at 1,572,864 external bytes. Both boots recorded zero allocation failures and two provider denials after the client rejected bootstrap, stream, DNS and reverse DNS.

The measured configuration uses DIO flash at 40 MHz, 32 MiB flash and 32 MiB PSRAM. Instructions and read-only data are fetched from PSRAM, with 64 KiB MMU pages. Flash auto-suspend is disabled. Yield during erase is enabled with a 20 ms duration and one tick. In IDF 6.1.1 at `051e4c4eb20346e043cdd47bc388fde75ff8af63`, `components/spi_flash/spi_flash_os_func_app.c:204–250` checks remaining flash mappings. XiP permits a cache-enabled path when no flash mapping remains, and a write can take the cache-disable path when one remains. The experiment timed local cancellation through the real driver. It did not trace which low-level path each individual flash transaction took.

| Section or file, bytes | #035 reader | #039 ordinary | Change |
|---|---:|---:|---:|
| Application | 2,301,072 | 2,478,800 | +177,728 |
| .iram0.text | 76,510 | 76,510 | +0 |
| .dram0.data | 28,610 | 28,610 | +0 |
| .dram0.bss | 11,888 | 11,928 | +40 |
| .flash.text | 1,930,336 | 2,098,784 | +168,448 |
| .flash.rodata | 264,744 | 274,016 | +9,272 |

## Initialization, preservation and installed images

COM8 identification, the current hardware handoff and repository reservations were checked. The pre-install factory app and binary partition table matched #035. The recorder read the dedicated 256 KiB range at `0x810000`, verified it against flash and recorded SHA-256 `033300a3aa2ae28844c6ef04fe8c04f098e6e191577b6bb1001dcd784d5693f4`. The private dump remains at `D:/g39ev/init/private-tor-state.bin`. It matched the independent preflight read. Explicit initialization erased and blank-verified only that range, then installed the initializer at `0x10000`. The second installation verified the partition table again and replaced only the factory app. Final recovery inputs include the previous image and the private saved partition. The #033, #035 and #037 archives were retained with their published hashes. COM14 was outside the run.

| Measured artifact | Bytes | SHA-256 |
|---|---:|---|
| Initializer app | 2,478,800 | `90359eac7760ef3ddbfbdea432d31e9f7182ca6eadaadd5aff54699c4b41327b` |
| Initializer ELF | 10,581,684 | `4e227918e9d256bdf4f33e125c42d7520baf66bf06ba24ed6b793ca4109732eb` |
| Installed ordinary app | 2,478,800 | `c94b742f1a6974656d8600065b15f53fc0536f973db1bad1ada3dc56fedebd0b` |
| Ordinary ELF | 10,581,684 | `7a204bbc85dbb5ed6811d83fda640291ef8ce487b946d2985101e3a1637eb4ce` |
| Shared tested Rust archive | 9,166,414 | `2f7045085279e95f6c34007621f46e0a6276d3cc09d6a90bcee26652dd9514b4` |
| Effective sdkconfig | 104,754 | `a1f7103be15eafc16d7a2b804ef1508701b412f06f62996c1fefd729a83d659c` |
| Cargo.lock | 218,558 | `e3c0d6a2871397d4b0e6bf939588da030bb9681e48f69d3634e0cdc6fc7ab4ca` |
| Initializer UART | 10,849 | `afb607840923cef124a749c5a99db22f4d770152dc77e4a455fe3507e0712d7c` |
| Ordinary UART | 10,845 | `fcbb2a5a281c337dd31e70ef7328914d8879ad2427bf93bbce264c5f13876e73` |
| Review artifact bundle | 14,410,644 | `d0fbce6e8e944c9159b4b29b971571b002341e63ca9e193b984640f4396f532b` |

Fresh preparation independently reproduced 2,141 files at `d018bfc6f83ba5984fb36fb91853537255a9aeb38ca57e3516bfeda363120085`. A second invocation of the published build entry point reproduced both measured apps and ELFs byte for byte, along with their sdkconfig, bootloader and partition table. The toolchain was nightly-2026-10-19 with the riscv32imafc-esp-espidf target and ESP-IDF 6.1.1. The Cargo.lock delta adds existing workspace dependencies to the probe. The versions and upstream revisions remain pinned. Every archive entry was read back and checked against its enclosed manifest. Separate file-only replay processes matched both live verdicts and all records byte for byte. Negative controls rejected false overlap, reversed timing, stale success, a missed deadline, a panic tail and incomplete output. [Overlay and input hashes](../../experiments/arti-p4-gate/manifest.json) · [Complete target images, ELFs, maps, sections, config, Rust archive and verification logs](../../experiments/arti-p4-gate/evidence/039-target-artifacts.zip)

## Remaining integration

The counted sink performs no socket operation. A future online caller must bind the active channel to the revocation signal and close or interrupt its I/O on cancellation or storage loss. It must still await the Guard usability decision before admitting application traffic. Trusted time, online entropy integration, real socket/TLS providers, live Arti bootstrap and Tor stream read/write cancellation remain open. No Tor READY state is exposed by this laboratory.

### Boundaries to preserve during online integration

The 500 ms evidence applies to the asynchronous activation waiter while physical storage finishes independently. The current synchronous `GuardMgr::store_persistent_state()` releases the GuardMgr mutex and then waits with `futures::executor::block_on(done)`. It still blocks its caller. Periodic and final flush callers, other synchronous state operations and the final persistence-worker join must be adapted before they run on the sole Tokio worker. `GuardGate::drop` joins physical storage completion and has no 500 ms cleanup guarantee.

The current gate retains one current request. Every accepted successor, including a maintenance snapshot, revokes the previous request even if it is active. Before supporting simultaneous circuits, extend checkpoint coverage and receipt lifetimes so unrelated valid active operations survive ordinary maintenance. Keep full storage-failure and owner-retirement revocation. Real channel handling must also observe revocation while waiting for Guard usability and during active I/O.

The current offline constructor and this checkpoint experiment do not yet install this admission boundary in a live Arti channel or circuit path. These integration requirements do not change the recorded cancellation results or the measured artifacts.
