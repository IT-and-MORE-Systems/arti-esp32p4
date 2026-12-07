SimpleGo Engineering Communication #038
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Implement the first Guard commit barrier and responsive cancellation during NVS writes
Routing
Setting	Instruction
Chat	New Codex chat: Native Tor #038 · Guard commit and cancellation
Model	GPT-6.2 Astra
Reasoning effort	High
Repository	IT-and-MORE-Systems/arti-esp32p4
Accepted baseline	acd12f457f47af4312d04beba353f182f8d6be9f, regular merge of PR #3
Branch	feat/guard-commit-gate
Worktree	A new dedicated worktree, for example C:/Projects/SimpleGo/arti-esp32p4-gate
Target	Waveshare ESP32-P4 v1.3 on COM8
Result	Working checkpoint/admission component, host race tests, complete P4 image, measured cancellation during real NVS work, report #039 and a review PR
Language	English in source, documentation and reports; German in conversation with Sascha


Implement this next functional milestone. Reuse accepted source, caches and evidence. Keep the existing offline client and its network providers disabled. The new admission test sink counts permitted attempts and performs no socket operation.

COM14 has now been reported available by Claude through Sascha. It is not a target of this assignment. Keep the Guition phone test as a separate board-specific handoff and completion notification so the phone team can restore its firmware.
Accepted starting point and scope
PR #3 is merged. The corrected validator passed both original raw UART captures, preserving all 30 writer and 25 reader records and both verdicts. Do not repeat that closure.

The installed #035 reader image is 2,301,072 bytes, application SHA-256 2a00049561fe4a3a338ec47c505aee047fd6f7836af068404e4920bf2330ad9d, ELF SHA-256 57e49f4547fbde65e8216a1ceb85476b567566063b94af2203dd2c7dfd2f1744.

The synchronous state manager completes set, commit and readback before returning success. Its slowest recorded near-limit replacement took 949,991 microseconds. The namespace mutex spans that operation, and health() also locks it. Preserve this durability contract; do not redefine a successful store as successful queue submission.

This milestone establishes local admission and cancellation mechanisms needed for later networking. It does not establish a Tor bootstrap, a usable SMP stream, or the complete sg_transport read/write cancellation contract.
1. Put persistence before the first Guard-dependent attempt
Inspect the prepared pinned Arti tree at 1feb307b60d84e6e87d5477728d2465b785e2f42. Confirm the actual selection, monitor, usability and persistence call sites before editing.

The accepted restart test selects a Guard, reports success, awaits usability and then stores state. That proves restart continuity. The new first-use test must instead:
1. Open validated storage and acquire ownership.
2. Select a Guard through the actual GuardMgr using the existing synthetic directory.
3. Capture and durably persist the actual sample containing the selected Guard.
4. Only after successful commit/readback permit the corresponding counted connection attempt.
5. Report its synthetic outcome through the normal Guard monitor.
6. Continue respecting Arti's separate GuardUsable decision before application-traffic eligibility.
Do not wait for GuardUsable as a prerequisite to making the first attempt; its result can depend on that attempt. A local persistence failure or cancellation before an attempt must be reported as abandonment, not as relay failure or success. Confirm the pinned monitor method or default-drop behavior.

Scope the barrier to traffic that depends on the selected Guard. Do not introduce a blanket rule requiring Guard selection before every Tor directory-bootstrap operation. Directory acquisition can be needed to select Guards. This experiment supplies a synthetic directory and keeps real networking disabled.

Use Arti's selection and sampling rules unchanged. A successful empty provisioning step or an unrelated circuit_timeouts write cannot satisfy this barrier.
2. Add a precise receipt and a fast health observer
Implement a small port-owned admission component, exercised by the target harness. Avoid a test-only duplicate of the logic intended for the future runtime.

Authorization must be tied to the mounted storage domain, owner acquisition, lifecycle/request generation and Guard identity or relevant checkpoint coverage. Define the point at which an attempt is admitted and how later failure revokes outstanding permissions and signals active operations.

A global healthy boolean is insufficient. A stale completion must not authorize a different Guard selection or a newer request. Previously committed coverage may be reused when its identity and lifecycle conditions remain valid; do not force a new flash write merely for an unchanged checkpoint.

Provide a bounded, memory-only health/status observation path. It must not acquire the namespace mutex or GuardMgr mutex, call NVS, serialize state or allocate memory. Any atomic fallback critical section must remain short and must never enclose I/O.

The observer must retain only small shared health/domain information, not a DurableStateMgr clone or writer capability. Otherwise the observer itself prevents the existing all-sessions-closed recovery condition.

Keep recovery domains distinct. The current owner epoch restarts at zero after remount; it alone cannot identify a new domain. Old observers, receipts and late completions must remain invalid after owner retirement or recovery, even while their observer objects still exist. Define and test generation exhaustion instead of permitting a wraparound authorization.

Storage eligibility is not Tor READY. Preserve the existing offline typestate and do not expose this gate's successful state as a bootstrapped transport.
3. Separate slow persistence from cancellation
Use one explicitly configured persistence worker with a bounded queue and bounded payload memory. A suitable starting limit is one active job and one queued job, with a defined busy/backpressure result. Do not create an unbounded blocking pool or an extra thread per store.

Keep the synchronous StateMgr contract. The activation/checkpoint operation awaits the worker's result asynchronously. The worker retains its owner capability and all buffers until the actual NVS operation finishes.

Inspect the pinned GuardMgr lock scope as well. Current upstream source holds its internal mutex while calling storage. Moving that entire call to another thread can still stall a task that needs the Guard mutex. Implement a small two-phase checkpoint or an equally explicit approach: capture the relevant owned state under the Guard lock, release it during slow persistence, and validate the checkpoint/lifecycle before issuing permission. Do not hold a GuardMgr or central runtime lock across the flash operation.

Order every affected guards write consistently with checkpoint revisions, including other GuardMgr or periodic storage paths. An older captured snapshot must not overwrite newer committed Guard coverage while a receipt for that coverage remains valid. Serialize these writes through the same path with revision checks, or provide equivalent stale-write rejection. Checking only the completion's permission is insufficient if the stale bytes have already replaced newer durable state.

Cancellation must:
- Invalidate admission and wake the affected waiter without waiting for either mutex.
- Skip a queued job that has not started when safe.
- Let an already-started flash operation finish with its buffers and owner alive.
- Reject any late success as authorization for the cancelled or superseded request.
- Preserve a late uncertain-storage failure even if its requester already cancelled.
- Require worker quiescence and release of old handles before recovery/remount.
Do not force-delete the task inside NVS. A cancelled waiter is not evidence that the durable update was rolled back. Separate prompt cancellation completion from eventual worker cleanup and deferred monitor reporting.

Set and measure worker stack size, priority and affinity explicitly. The existing timer-only Tokio runtime has one worker. Do not run slow persistence on that worker or rely on inherited pthread defaults without checking their effect.
4. Prove the semantics with focused host tests
Use the real GuardMgr for selection/checkpoint semantics, the new admission component and a counted attempt sink. Use a controllable backing medium for deterministic race order. Preserve existing ownership, uncertain-write and offline-denial regressions affected by the changes.
Case	Required observation
Commit or readback held pending	No counted Guard-dependent attempt is admitted.
Successful current checkpoint	The intended Guard-dependent attempt becomes admissible.
Empty snapshot or unrelated-key write	Does not satisfy the Guard checkpoint.
Set/commit/readback failure	No new authorization; uncertain failure remains latched.
Cancel before execution	Waiter completes cancellation and the queued job cannot authorize later.
Cancel during the write	Waiter completes without waiting for the medium; late success cannot reopen admission.
Late uncertain failure after cancellation	Failure remains visible and blocks later admission.
Selection or lifecycle changes	Old checkpoint receipt cannot authorize the new selection/request.
Older snapshot attempts to commit after a newer checkpoint	The newer durable Guard coverage and its valid receipt remain consistent; the stale write cannot replace it.
Ownership transfers away and back	Earlier completion and permission remain stale.
Last-owner retirement and recovery	Old observers do not keep the namespace alive or become valid for the new domain.
Local refusal before an attempt	Guard-monitor outcome is abandonment, without penalizing or confirming a relay.
Queue full or generation exhausted	Defined bounded failure, without lost initial checkpoints or stale success.
Slow storage with status/cancel queries	Queries do not wait for the namespace or GuardMgr locks.


Include a test that deliberately blocks persistence while cancellation finishes. Ensure the test would fail if cancellation acquired either blocking mutex. Preserve unknown Guard fields and the actual serialized record format.

Document the future insertion point between selection/checkpoint and the corresponding channel/circuit attempt. Keep the eventual online handling of an already active connection explicit; the counted sink is not evidence that real sockets have been closed.
5. Exercise the same component on the P4 during real flash activity
Create a separate experiment/overlay, for example experiments/arti-p4-gate/. Keep the accepted volatile and durable-state profiles reproducible. Preserve pinned dependencies, exact additional provenance, the 16 KiB main stack, existing stack guards, the smaller SQLite option and its 1,572,864-byte arena.

Link the actual admission component and worker into a complete early-revision Waveshare image. The P4 workload must use the real NVS backend. Host tests establish real Guard semantics; if the full synthetic directory fixture stays host-only, identify exactly what Guard checkpoint data the device uses and which semantics the hardware does and does not exercise.

Use changed near-limit snapshots and enough replacements to exercise NVS reclamation, with the selected Guard record preserved. Twelve changed near-limit replacements are a reasonable starting workload. Do not substitute sleep for target flash activity or count identical-write skips as flash-overlap samples.
Timing evidence
For each measured write/cancellation trial, retain:
- Write/request identity and lifecycle generation.
- NVS set entry and exit timestamps.
- Planned cancellation-request due time.
- Actual cancellation-call entry and return.
- Time the affected activation/checkpoint waiter completes.
- Final write result and final gate/storage-health state.
Demonstrate actual overlap, such as:

set_enter <= cancel_call < set_exit

Report cancellation-call duration, call-to-waiter-completion latency, requester scheduling lateness and planned-due-to-completion latency. A requester that only starts after the write finishes must not produce an apparent overlap success.

Use the 500 ms cancellation budget as the acceptance target for the real local activation/checkpoint wait. Report maxima, sample counts, timing resolution and all trials that missed overlap. A substantial requester stall must remain visible and be investigated even when the callback itself later returns quickly. This does not yet prove C2 cancellation of real Tor stream reads or writes.

Record effective XiP/flash configuration. The pinned ESP-IDF has different cache and scheduler paths depending on XiP and remaining flash mappings. The 949,991-microsecond store measurement was not a measurement of continuous scheduler suspension. Thread/core separation alone is not timing evidence.

The existing lab_phase() uses a non-atomic sequence and prints UART. Do not call it concurrently from timing tasks. Collect bounded timestamp records in RAM and emit them after the measured interval, or explicitly serialize noncritical reporting.

Measure worker/task cleanup, stack margins, internal and PSRAM use, queue/payload peaks, fast-status latency and app/section sizes. Keep the existing offline-provider-denial evidence.
6. Make the laboratory state transition explicit
COM8 still contains the #035 synthetic record under guards, plus near-capacity padding. It is not a live GuardMgr state. Deserialization failure must never trigger automatic repair or reprovisioning.

This continues Sascha's existing full P4 laboratory authorization on COM8. Verify the chip, revision and flash capacity and check for any later board reservation before writing.

If reusing tor_state at 0x810000 for this new experiment:
1. Preserve a hashed dump of that dedicated 256 KiB range and the existing #035 image/recovery references.
2. Use an explicit, recorded laboratory initialization operation for that exact partition.
3. Provision valid synthetic Guard-state data for the new test.
4. Keep ordinary startup strictly on open_existing.
The deliberate laboratory reset is separate from application error handling. Do not automatically erase on missing, corrupt or incompatible state. Do not modify the default NVS, PHY, C6 firmware, eFuses, Secure Boot or flash-encryption settings. COM14 is available for a separate phone test but is outside this assignment.

Retain the existing #033/#035/#037 archives. Keep new raw state dumps private and log no real keys, Wi-Fi credentials, Guard/server addresses or state payloads.
7. Publish the implementation and evidence for review
Archive this assignment at docs/engineering/038-guard-commit-assignment.md and the result at docs/engineering/039-guard-commit-results.md.

Include:
- Actual pinned Arti call sites and the implemented admission boundary.
- Receipt/domain/owner/lifecycle semantics, retirement, recovery and failure notification.
- Worker limits, lock scopes and cancellation behavior.
- Host race results, complete target artifacts and source/input hashes.
- Raw UART and independent replay with the strengthened panic, completeness, board, resource and cleanup checks.
- Real flash-overlap measurements, scheduling lateness, all missed-overlap trials and maximum observed latencies.
- Explicit state initialization actions and preservation of earlier evidence.
- Resource changes and the remaining conditions for real networking.
Add focused negative replay controls for false overlap, invalid timing order and stale-success acceptance. Reuse the strengthened validator rules; do not reintroduce the closed #036 parsing gap.

Update the roadmap and hardware handoff to the actual measured and installed state. Keep COM14's reported availability separate from this COM8 assignment.

Publish the branch with a normal push and open a review PR. Do not merge this new concurrency/admission implementation before review. If the measured deadline fails, retain the evidence and fix the concrete scheduling/locking issue within this scope; do not relax the threshold or hide late trials.

The next networking work still needs trusted time, online entropy integration, real socket/TLS providers and live Arti bootstrap. A successful storage gate alone does not establish Tor READY.
References
- Accepted review closure #037
- Durable-state implementation and measurements #035
- Accepted real Guard restart test
- Frozen transport contract
- Pinned ESP-IDF flash concurrency implementation
Official generated GuardMgr and monitor documentation informed the source inspection. It is not a substitute for checking the already prepared pinned Arti tree.