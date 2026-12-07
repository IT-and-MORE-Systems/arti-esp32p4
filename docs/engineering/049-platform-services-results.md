# SimpleGo Engineering Communication #049

**7 December 2026 · Native Tor Engineering · offline Waveshare platform services**

The ordinary platform probe and the separate injected-failure probe ran on the Waveshare ESP32-P4 v1.3. The ordinary probe is installed on COM8. The active Guard record was revision **42** before the first installation. Subsequent private comparisons covered all 262,144 bytes of its partition. [Assignment #048](048-platform-services-assignment.md) · [Hardware handoff](../../HARDWARE.md)

## Entropy ownership and routing

The P4 application establishes one boot-lifetime provider before constructing SQLite, RNGs or the Tokio executor. The profile query in the boot banner returns a constant. A short critical section publishes a statically allocated FreeRTOS mutex. That task mutex serializes source enablement, startup sampling, continuous health state, fills and counters. The Windows test implementation uses an exclusive SRW lock. The fixed source callbacks have static linkage lifetime and require no registration heap or teardown.

The pinned second-stage bootloader disables its early entropy source in `bootloader_utility.c` immediately before loading the application. In the application build of `bootloader_random_esp32p4.c`, re-enabling resets the ADC, selects the XTAL clock, configures ADC1/channel 10 and enables digital triggering. The revision-3 TRNG branch is excluded by the early-silicon configuration (minimum 0, maximum 199, observed 103). The normal RNG implementation reads the hardware register. The bring-up fixed-pattern option is disabled and the provider refuses to compile with it enabled. The general non-RF documentation and activity on the separate C6 cannot establish the state of this P4 source at app entry. [Pinned source and configuration hashes](../../experiments/arti-p4-platform-services/evidence/inputs.json)

| Compiled consumer | Evidence at the boundary |
|---|---|
| getrandom 0.2.17 and 0.4.3 | Both ESP-IDF modules call `esp_fill_random`. The app linker redirects these references to the provider. The probe calls each crate directly and requires a counter increase. |
| rand 0.8.8 / rand_core 0.6.4 and rand 0.10.3 / rand_core 0.10.1 | Each first ThreadRng use increments the provider count. Final ELF call edges cover thread-local initialization and reseeding. The probe explicitly enables the 0.8 std/ThreadRng path. |
| Rust std and Tokio | The pinned ESP-IDF std seed implementation calls the intercepted function. A fresh task-local RandomState seed is counted. Tokio's scheduler seeds from RandomState and may reuse that task-local seed. The offline executor exercises the scheduler. |
| IDF libc | The probe counts `getentropy` through libc `getrandom` and the wrapped fill. Disassembly also checks the hardware word API's direct callers. |
| SQLite | The probe calls the registered private VFS's actual xRandomness slot. It must complete a checked fill before returning the requested length. Both calendar slots call the platform owner. |
| Arti Ed25519 | A counted SysRng seed initializes upstream StdRng, which supplies the real tor-llcrypto Ed25519 keypair generator. The key stays inside the process. |

The ordinary link has one direct caller of the hardware fill, `platform_source_read`, and the hardware fill is the sole direct caller of `esp_random`. Historical direct NVS nonce code is excluded from this link. SQLite's PRNG and upstream Rust generators may produce cached output between seeds. The provider tracks source calls, not every byte emitted by a seeded generator. getrandom 0.3.4 and rand 0.9.5 occur in the workspace lockfile but are absent from this target's normal dependency graph. Rustls, futures-rustls, crypto primitives and IDF libraries in build inputs do not establish live TLS operation. The runtime denies transport, has no TLS engine integrated for handshakes and does not start DNS, SNTP, directory acquisition or Tor bootstrap. [Locked target graph](../../experiments/arti-p4-platform-services/evidence/target-tree.txt) · [Linked caller inventory](../../experiments/arti-p4-platform-services/evidence/ordinary-routing.json)

### Health and failure behavior

The sample unit is one byte returned by the hardware API, before any software generator is seeded. The startup gate discards one complete 512-byte window. A run of 12 identical bytes fails on byte 12. Each nonoverlapping 512-byte window uses its first byte as the reference. The twentieth occurrence fails, including the first. The repetition and window counters persist across 64-byte chunks and caller boundaries. A nonempty fill succeeds only when every requested byte passed. A zero-length request succeeds without touching the pointer, state or hardware.

On failure the provider latches FATAL, clears the complete failed destination with volatile writes and enters the nonreturning stop while holding the mutex. It emits only a fixed entropy status. ESP-IDF's silent panic path stops the execution context and resets the device. Fresh boot requires startup tests again. In the fault image a retained diagnostic marker holds the expected panic reboot before Rust starts. The ordinary image contains no fault-arm symbol. No cached generator in the stopped application can return another result. These byte-stream checks detect gross failures. The samples are hardware API outputs, including IDF's hardware-register mixing. They provide no analog noise measurement, minimum-entropy estimate or certification. [Provider source](../../experiments/arti-p4-platform-services/files/p4-image/main/entropy.c)

Both host GCC and RISC-V GCC compiled the adapter against read-only copies. The target object has exactly three undefined symbols. The compile-only phone adapter calls `sg_entropy_ok`, `sg_entropy_fill` and `sg_entropy_fatal` against the byte-matched public declarations. It leaves ADC ownership with the core. A failure detected elsewhere in the future core pool must notify a target-wide stop or synchronously fence all in-flight operations and cached generators. Seed-time health checks alone leave an execution interval after a seed. Cross-component integration and the core's repeated-startup-failure UI policy remain phone work.

## Calendar owner and admission

Cold construction stores no UTC. One mutex protects the UTC/monotonic anchor, source, validity and checked generation. Snapshots advance the anchor with elapsed monotonic time. The owner accepts representable Unix milliseconds from 1970 through the final millisecond of year 9999. Negative or oversized inputs return an error. Advancing beyond the supported maximum retains the boundary estimate with invalid status. Tests cover both sides of the signed-32-bit seconds transition.

The probe opts into development manual time. The production-policy instance leaves manual time untrusted. Network and TOR_VERIFIED updates are evaluation estimates. RTC promotion requires an already trusted owner and explicit continuity since a trusted set. The build floor can classify an untrusted estimate as plausible. A new boot cannot promote a saved lower bound, a firmware date, or ambient system time to trusted UTC.

The platform runtime checks trust before constructing the executor and rechecks its generation at return. Its infallible Arti wallclock reads the owner. The UTC-dependent operation checks admission, increments its underlying-read counter, evaluates a half-open document validity interval through the actual runtime trait, then validates the same generation at publication. Revocation keeps the advancing best estimate for existing trait readers, rejects new guarded reads and rejects prior pending results. SQLite returns SQLITE_IOERR for unavailable or untrusted UTC and writes Julian time only on success. Tokio waits, cancellation, heartbeat and the existing CLOCK_MONOTONIC coarsetime path are independent of these updates.

The proof covers this offline constructor, interval check and VFS. Live background-task retirement, TLS-specific time checks and autonomous production cold-boot freshness are open. Consensus signatures establish authorization of a document. NETINFO, HTTP Date and consensus timestamps provide no automatic trust promotion. Frozen sg_time API v1 cannot supply an atomic current estimate, status and generation. A phone adapter needs a consistent read/update/notification protocol with the core clock owner before it can enforce these admissions. [Runtime and SQLite overlay](../../experiments/arti-p4-platform-services/platform.patch)

## Regression and hardware evidence

The Windows suite compile-checks the frozen adapter and exercises cold use, startup failure, exact continuous cutoffs split across calls, reference-window rollover, partial-fill clearing, concurrent use and the held fatal latch. Isolated children prime both upstream ThreadRng caches and trigger faults separately through the two ESP-IDF getrandom implementations and the actual SQLite callback. Each child must emit its detected-fatal marker, exit with code 48 and produce no normal-success marker. Restoring either Windows getrandom backend or SQLite's original BCrypt path bypasses the injected fault and makes the original oracle fail.

The same probe code exercises SQLite, trusted-UTC admission, clock advancement and stale publication on the host. Separate tests exercise production manual rejection, RTC continuity, time64, estimate overflow, concurrent snapshots, heartbeat and oneshot cancellation during clock jumps. Restoring ambient SQLite time, ambient runtime time or generation-blind publication breaks a corresponding regression. Each full host run owns its build cache. During development a shared cache reused a newer generation-blind negative-control object across source copies. The isolated run avoids that false failure. Untouched client persistence and FIFO regressions retain the accepted #045/#047 evidence. [Host verdicts](../../experiments/arti-p4-platform-services/evidence/host.txt)

The first physical attempt stopped in rand 0.8 at unsupported `pthread_atfork` (error 88), before injection. Its repeated resets were rejected. The corrected target-only cfg selects rand's existing no-fork branch on ESP-IDF. Hosted fork-aware platforms retain upstream behavior. The final fault run records both caches seeded, the Arti crypto seed, one fixed fatal marker, one expected software reset and the held boot. The ordinary run records both network denials and zero calls to the instrumented NVS mount/open/set/commit paths. The 1.5 MiB SQLite arena uses PSRAM. The application does not open the Guard namespace. [Fault capture](../../experiments/arti-p4-platform-services/evidence/fault.raw) · [Ordinary capture](../../experiments/arti-p4-platform-services/evidence/ordinary.raw)

| Ordinary COM8 measurement | Observed |
|---|---:|
| Startup enable and 512-byte gate | 8,337 µs |
| First measured 32-byte fill | 512 µs |
| Worker timer across forward/backward UTC updates | 98,097 µs |
| Minimum free internal heap / PSRAM | 382,232 / 30,501,280 bytes |
| Main / worker sampled stack reserves | 12,680 / 23,296 bytes |
| Main entry / worker / final phase task count | 6 / 7 / 7 |
| Allocation failures / protected storage calls | 0 / 0 |

| Image identity | Regular | Injected fault |
|---|---|---|
| Application bytes | 1,574,896 | 543,360 |
| Application SHA-256 | 211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6 | 4b04cef3beb201e26446519b05c620027783d92a4d38870b8fe8b4ac5236ad58 |
| ELF SHA-256 | 1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f | 54801427eb8801b3e0015b95e69a63464e51b70e51c128867be8b4bb8905d446 |
| UART SHA-256 | 71e4d7c31de0e6661c76ec96bab3ffe42133a988fa987cf43b54488007d90aca | 48cf58b1cb6a4b951c615b0a8837acd70494f5b681756f608352b494209f8658 |

The measurements describe this stateless offline probe. They include boot and allocator minima as reported by IDF and task-specific stack high-water samples. A final phase sampled during runtime shutdown is not a task-retirement proof. The latency measurement for the first 32-byte fill includes provider instrumentation around its call. The monotonic worker interval includes recording its phase. Production messenger overhead and entropy quality require different evidence.

The driver matched the previously recorded board identity, P4 v1.3, 32 MiB flash, the actual installed #045 app and the partition table before its first write. Each installation wrote only the factory app at 0x10000 and checked readback. The private active NVS blob was reconstructed using the pinned IDF parser, chunk CRCs and the Arti envelope CRC. The Guard object contained revision 42. Every full-partition comparison matched the original private read. A final read verified the installed regular application, followed by another successful regular boot. Bootloader, partition table, C6, SD and COM14 received no writes. The #045 recovery application and the older private migration dump retain their recorded identities. [Current hardware state](../../HARDWARE.md)

## Reproduction and limits

The worktree starts at merge `f63e8d460bb508643424b65069701db0556096c6`. Preparation first verifies the composed #045 tree and its 2,147-file digest. A separate clean preparation reproduced the 2,188-file platform source. Toolchain inputs are Arti `1feb307b60d84e6e87d5477728d2465b785e2f42`, Rust `nightly-2026-10-19` and ESP-IDF 6.1.1 at `051e4c4eb20346e043cdd47bc388fde75ff8af63`. The target retains the early-P4 board layout, 16 KiB main stack, hardware guard, FreeRTOS canary and accepted PSRAM allocation/XIP settings. Silent panic reboot prevents exception register or stack dumps during entropy failure.

Fresh extraction of the target archive reproduced both verdicts. Mutation controls rejected a wrong ELF, incomplete or duplicated runs, fabricated success, missing consumer evidence, unexpected panic, a reboot without the fatal marker, a missing held boot and a plausible altered counter. SHA-256 binds the published images and captures to this review. UART itself is unsigned. The before/after comparison establishes the partition contents at the observation points. The link audit and NVS counters cover the exercised software paths. [Matched targets](../../experiments/arti-p4-platform-services/evidence/049-targets.zip) · [Input identities](../../experiments/arti-p4-platform-services/evidence/inputs.json) · [Replay controls](../../experiments/arti-p4-platform-services/evidence/replay-controls.txt) · [Reproduction commands](../../experiments/arti-p4-platform-services/README.md)
