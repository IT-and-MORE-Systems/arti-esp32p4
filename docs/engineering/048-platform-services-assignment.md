SimpleGo Engineering Communication #048
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Implement offline platform entropy and time services for the next Tor networking milestone
Routing and baseline
Setting	Instruction
Chat	Start a new Codex chat in the arti-esp32p4 project
Suggested title	Native Tor #048 · Entropy and Time
Model	GPT-6.2 Astra
Reasoning effort	High
Repository	IT-and-MORE-Systems/arti-esp32p4
Base	f63e8d460bb508643424b65069701db0556096c6
Branch	feat/platform-services
Suggested separate worktree	C:/Projects/SimpleGo/arti-esp32p4-platform
New experiment	experiments/arti-p4-platform-services/
Result	Working provider code, routing evidence, host regressions, complete P4 image, focused COM8 results, report #049 and an open review PR
Hardware	Existing Waveshare COM8 laboratory authorization; check the current handoff before use
Language	English in source, documentation and reports; German in conversation with Sascha


PR #5 is merged. Independent closure checks confirmed ordered parents 2b8042ccaa097bfc343b566c94b8bb7b2dc144ca and fb984fab6ea8218b67ce0f61c74f0dae025acc81, identical merge/PR-head trees, and exactly three documentation changes over implementation 3d85c2709ce0ddc4134539c710ebbe545a813762. The other 171 entries are unchanged. Reuse that acceptance.

Use the existing pinned Arti, Rust and ESP-IDF toolchain. Inspect a pre-existing branch/worktree before reusing its name. Preserve the completed feature worktree.
Objective and boundary
Implement the platform services that an eventual real Tor runtime can consume:
1. One explicit entropy boundary with source initialization, health state, failure handling and coverage of the actual linked consumers.
2. One coherent calendar-time owner with explicit provenance/validity and an advancing estimate, while keeping deadlines monotonic.
3. A separate offline probe that exercises those services on the P4.
This is an implementation milestone. The dependency/source audit is the first implementation step, followed by code and tests. Real TCP, TLS handshakes, DNS, Tor bootstrap, SMP integration and production cold-boot time acquisition are later work. Retain the current network denials.

The standalone build must remain independent of a SimpleGo checkout. The later phone adapter delegates to the existing core contracts; it does not become a second owner of device entropy or time policy. Keep the platform boundary experimental and internal rather than freezing another product API.
A. Start from the composed prepared tree
Inspect the final tree after all existing overlays. Earlier intermediate files are insufficient:
- The resources overlay already enables the P4 entropy source in app_main() before entering Rust and sets lab_entropy_ready. Consolidate that initialization into the new provider.
- The private SQLite VFS still calls esp_fill_random() for randomness and gettimeofday() for calendar time.
- The current session profile uses create_lab(): fixed 2026-01-02 plus explicit test aging. The ordinary runtime fallback is ambient SystemTime::now().
- Monotonic time is already distinguished through Tokio/Instant and the coarsetime ESP-IDF patch. Preserve that behavior.
- A Rustls feature in the dependency graph is not proof of a functioning TLS provider or its entropy/time integration.
Add an opt-in overlay/profile on the accepted tree. Preserve the historical session preparation and all #043/#045 source and evidence identities.
B. Entropy provider
Ownership and initialization
Create a bounded, thread-safe provider with explicit initialization, ready and fatal states, and a defined callback lifetime. Install it before constructing consumers that can request or seed randomness, including SQLite and the Tokio/Arti path.

For the standalone Waveshare provider, preserve the existing explicit hardware entropy initialization under one owner. Verify the exact early-revision P4 source and configuration, including disabled fixed-pattern/bring-up RNG options. Record the relevant source/config identities.

The pinned IDF sources deserve attention: its random documentation describes retained SAR entropy on non-RF targets, while bootloader_utility.c calls bootloader_random_disable() before application transfer. The accepted laboratory already deliberately re-enables it. Resolve the actual boot/application path using the pinned source and configuration. Wi-Fi activity on the separate C6 does not establish P4 entropy readiness.

Provide a compile-only SimpleGo contract adapter that delegates to sg_entropy_fill, sg_entropy_ok and sg_entropy_fatal. It must not reinitialize the core's ADC or modify the frozen header. Compile-test this adapter against read-only copies of the approved public declarations, without linking an invented core implementation into the normal standalone build.
Actual consumer routing
Inventory the resolved target lockfile, features and seed boundaries. The recorded notices include getrandom 0.2.17/0.4.3 and multiple rand generations; confirm what the new profile actually selects.

Both recorded ESP-IDF getrandom backends directly call esp_fill_random() and return success. A libc getrandom() wrapper alone misses them. The 0.2 custom-registration fallback also does not replace its supported ESP-IDF backend. Choose a minimal explicit backend patch or interception mechanism and prove the resulting calls in the target build; do not infer coverage from a feature name.

Cover:
- Every reachable getrandom backend and its rand/rand_core consumers.
- Relevant Rust standard-library/native seeding paths.
- SQLite's actual xRandomness callback.
- Cryptographic paths selected and exercised by this profile.
Retain a clear inventory of future crypto/TLS consumers that remain disabled and untested. Do not select or port a new TLS engine as a side effect of this task. Preserve upstream cryptographic generators; introduce no homegrown cipher or DRBG.

Prove routing with the source/feature graph plus target call counters, link/disassembly evidence or an equivalent direct check. Fault tests must detect a deliberately restored direct hardware/OS path. Keep hosted OS behavior unchanged outside explicit injected test configurations.
Failure contract and cached generators
Preserve the frozen contract's zero-length success, thread safety, destination zeroing on failed fills, fatal latch and absence of fallback. Infallible consumers must not receive zero-filled or partial output as successful randomness. Do not rely on a short return from SQLite's random callback to establish this guarantee.

An already-seeded ThreadRng can produce output without reseeding. Returning a seed error alone therefore does not stop cached generators.

For this standalone milestone, prefer a nonreturning target-wide fatal stop once the provider detects fatal entropy failure. Latch and clear the failed destination before stopping, log only a fixed status and avoid automatic retry through a second source. If an implementation keeps the system running after failure, it must instead prove that cached output and affected operations cannot remain usable.

Test the actual cached-generator paths in isolated host children, after priming the selected rand families. No normal success marker may follow the detected fatal condition. Avoid unwinding through C/Rust FFI.

The future phone adapter needs an explicit account of failures detected elsewhere in the shared core pool. Delegating seed fills does not by itself fence an already-seeded Tor generator. Document the required health checks/owner notification or global-stop integration; do not claim that cross-component failure integration is complete without evidence.
Health checks
Implement startup and continuous repetition-count/adaptive-proportion-style checks as gross-failure detectors. Specify the sample unit, window, cutoffs, startup requirement and retained state across fill calls. Use deterministic threshold-boundary tests, faults split across calls, failure after prior success, partial-fill failure, concurrent access and permanent-latch checks.

Publish READY and release nonempty output only after hardware initialization and all startup checks pass. Preserve the frozen zero-length success exception.

Use bytes observed from the hardware API before any software conditioning or DRBG seeding. Describe them accurately: they are not a direct measurement of analog raw noise. These checks do not establish a minimum-entropy estimate or standards compliance. Keep thresholds explicit; do not derive an entropy-quality claim from a short board run.

Never publish random samples, keys, seeds, DRBG state or fingerprints derived from those secrets. Counters, state transitions, configuration identities and timing/resource data are sufficient.
C. Time owner and runtime wiring
Provide a coherent snapshot containing the current UTC estimate or its absence, provenance, validity and an internal update generation. Anchor an explicitly supplied UTC value to the monotonic source so it advances naturally. Use bounded synchronization and checked arithmetic, including time64 values around 2038.

Keep sleep, timeout, cancellation and heartbeat deadlines on the existing monotonic clock. Calendar updates must not move those deadlines.

Cold boot starts unset/untrusted, regardless of an ambient OS value. Apply the frozen policy:
- Manual time may be trusted only in an explicit development configuration.
- Plain network time is not trusted and SNTP remains disabled.
- RTC trust requires proven continuity since a trusted set.
- TOR_VERIFIED is an evaluation source, not automatic trust.
The actual Arti wallclock trait is infallible. Implement explicit readiness/admission checks for work requiring trusted UTC and wire the new runtime path to the owner. An unavailable source must not silently become epoch zero or a trusted host timestamp. After trust loss, preserve a defined best estimate for internal reads while rejecting new guarded work and stale-generation completion.

Apply this check to the new platform-backed offline runtime construction/admission path and the actual UTC-dependent adapter operation used by the probe. Validate its generation when publishing the operation's result. Exercise that real path in the regression, not a separate demonstration callback. Limit the claim to these tested offline entry points; full live-task cancellation is not part of this milestone.

Exercise the real runtime adapter and SQLite calendar callback rather than only testing the new owner in isolation. Define the SQLite behavior when UTC is unavailable and prevent a hidden return to ambient gettimeofday(). Full live Tor background-task retirement and the future TLS provider's separate clock path remain outside this offline proof.

The frozen sg_time.h provides status/set operations, not an atomic current-time/status snapshot or generation. Preserve API v1. Document the future adapter's synchronization requirement; do not present unrelated reads as a coherent snapshot or install a second production trust policy in the Tor component.
Required time tests
- Unset/invalid time rejects guarded work before its counted underlying callback.
- Explicit development manual seed advances; production-policy tests do not trust it.
- Large forward/backward UTC updates leave monotonic waits, cancellation and heartbeat progress intact.
- Concurrent reads observe complete snapshots, and trust loss/update invalidates the appropriate generation.
- A new boot cannot infer freshness solely from a saved lower bound, a firmware build date or stale system time.
- Overflow and time64 conversion boundaries produce defined outcomes.
- The actual runtime and SQLite paths use the owner, with no DNS, NTP or network fallback.
For the first later controlled live laboratory bootstrap, explicit development-only manual UTC is already allowed by the contract. Autonomous production boot after an unknown powered-off interval remains a separate trust decision. A valid consensus signature proves that document was authorized, not that it is current. Do not turn a consensus timestamp, relay NETINFO or HTTP Date into trusted time automatically. A new signed-time distribution protocol is not required for this task.
D. Protect the accepted fixture
The current January laboratory clock and synthetic Guard data belong together. Feeding current UTC into that namespace can age or change the Guards.

The #048 device probe must therefore be stateless with respect to the existing tor_state partition: do not mount or write that namespace, migrate it, erase it or allocate another flash partition. Use a volatile/isolated backend for any client integration needed by the probe. Host client integration uses temporary state.

Keep the accepted #045 recovery application and private dump reference. The last observed Guard revision is 42; running the ordinary recovery image again advances its workload. Avoid accidentally executing it between bootloader inspection and flashing. Report any observed change rather than resetting the fixture to an assumed value.
E. Validation and COM8 run
1. Verify the base, frozen header hashes, locked inputs and new overlay manifest. Preserve existing source/evidence and keep new test-only injection hooks out of the ordinary target profile.
2. Run focused host tests for provider initialization, health/fatal behavior, real consumer routing, cached generators and the clock/runtime cases above. Include deliberate bypass/old-behavior substitutions so a passing wrapper-only test cannot conceal an unchanged consumer. Reuse accepted tests for untouched components.
3. Build and link the complete new Waveshare P4 v1.3 profile with the pinned toolchain and the accepted board configuration. Preserve stack guards, the 16 KiB main stack and established PSRAM allocation policy. Record complete inputs, image/ELF identities, configuration and source preparation digest.
4. Use the existing COM8 authorization after checking current reservations and identifying the expected ESP32-P4 v1.3/32 MiB flash board. Keep the existing bootloader and partition table; replace only the validated compatible factory application. COM14, C6 firmware, SD, eFuse settings, Secure Boot and flash-encryption changes are outside scope.
5. Capture a focused positive device run covering initialization, actual compiled RNG entry points, SQLite callbacks, concurrent use, advancing calendar time and monotonic behavior during UTC updates. Record heap/PSRAM minima, stack reserves, initialization/fill latency and allocation failures. Do not call these the integrated messenger overhead or compare unlike workloads as a footprint improvement.
6. Establish the target fatal path with a separately identified injected-failure probe where host evidence cannot prove the ESP-only routing. Capture an explicit expected-failure verdict; a reboot alone is insufficient. Leave the regular new platform probe installed and identify it in the handoff. Keep ordinary evidence separate from injected-failure evidence.
7. Check that the existing tor_state partition is unchanged using private before/after hashes and zero relevant write-call counters. Keep reads/dumps private and control bootloader exits so these checks do not run the old advancing workload. The platform probe needs no NVS or SD writes.
8. Independently replay the captured data using the matched ELF/image. Reject wrong identities, incomplete runs, unexpected panic/reset sequences and fabricated success records. Report the precise limits of the hardware proof.
Publication and acceptance
Archive this assignment at docs/engineering/048-platform-services-assignment.md. Publish implementation and evidence with docs/engineering/049-platform-services-results.md, update the roadmap and hardware handoff, push the separate branch and open a review PR against main. Leave that PR open for review.

Report:
- The actual provider ownership and initialization order.
- Every covered RNG/calendar consumer, routing proof and remaining disabled path.
- Health-check parameters and exact fatal/cached-output semantics.
- Clock policy, generation behavior and the unresolved production cold-boot trust boundary.
- Host regression and negative-control results.
- Source/feature/toolchain identities, target hashes, UART/replay results and measured resource use.
- Installed COM8 image and confirmation that the accepted persistent fixture was preserved.
A successful outcome is working, reviewed-ready offline platform services with target evidence. It does not claim live Tor, production clock freshness, entropy certification or completion of the SimpleGo adapter integration.
Frozen contracts and primary references
Frozen SimpleGo base: c7fcc579123d780fe0f25b75feaafa90f5ba9a1b.
Header	SHA-256
sg_entropy.h	067a144936f4d36142023a3141702496eea4b498364ee33321b4e36415c1f973
sg_time.h	6da5d0ed230b1128d50a234af59402e4d471b30f195f7f16faceeb769b5592a4


- Accepted closure #047
- Frozen entropy contract
- Frozen time contract
- Existing early entropy setup
- SQLite VFS before subsequent overlays
- Accepted runtime clock overlay
- Pinned P4 entropy enable/disable source
- Pinned bootloader handoff
- getrandom 0.2.17 ESP-IDF backend
- getrandom 0.4.3 ESP-IDF backend
- ESP-IDF 6.1.1 System Time
- ESP-IDF 6.1.1 ESP Timer
Use the local locked crate checksums and pinned SDK tree to verify the final implementation inputs. The references above informed this assignment; they are not a substitute for its build and runtime evidence.