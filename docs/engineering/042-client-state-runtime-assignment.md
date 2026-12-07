SimpleGo Engineering Communication #042
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Integrate a client-owned persistence session with asynchronous maintenance and independent operations
Routing
Setting	Instruction
Chat	New Codex chat: Native Tor #042 · Client runtime and concurrent operations
Model	GPT-6.2 Astra
Reasoning effort	High
Repository	IT-and-MORE-Systems/arti-esp32p4
Accepted baseline	2b8042ccaa097bfc343b566c94b8bb7b2dc144ca, regular merge of PR #4
Branch	feat/client-state-runtime
Worktree	A new dedicated worktree, for example C:/Projects/SimpleGo/arti-esp32p4-runtime
Target	Waveshare ESP32-P4 v1.3 on COM8
Result	Client-owned session, asynchronous maintenance, independent operation lifetimes, host tests, P4 measurements, report #043 and a review PR
Language	English in source, documentation and reports; German in conversation with Sascha


Implement this functional milestone. Reuse the accepted source, build caches and evidence. Keep real network providers disabled and preserve the historical experiments as reproducible baselines. COM14 remains outside this assignment.
Accepted starting point
PR #4 is merged. Its final head is a71974eb67c7a0b63e6669023343934a19b21872; the accepted PR #3 merge is the first parent of the new baseline. The closure changed only five documentation files. Do not repeat that closure or its hardware measurements.

The installed #039 ordinary COM8 image has SHA-256 c94b742f1a6974656d8600065b15f53fc0536f973db1bad1ada3dc56fedebd0b. Its 24 cancellation trials met the local activation deadline, but its hardware probe starts a separate GuardGate using client.lab_state().

The current create_device_offline implementation owns the state manager and private directory cache. The device overlay installs Inner::Offline with dormant/status/settings receivers; it does not yet construct the operational GuardMgr/CircMgr. Account for that distinction explicitly. This assignment adds actual client-owned runtime state, rather than attaching a second independent gate to the probe.
1. Make the client own the session
Add a port-owned persistence session to the actual offline client lifecycle. At minimum, the session owns a real GuardMgr, the acquired durable-state owner and the bounded persistence coordinator. Establish the ownership before publishing the session or launching its maintenance tasks.

Host and P4 workloads must obtain admission, maintenance, status and shutdown through that session. Do not create another standalone writer in the probe. Future live construction must reuse the owned Guard state and coordinator instead of starting a separate GuardMgr with unrelated ownership.

Inspect the prepared pinned Arti tree at 1feb307b60d84e6e87d5477728d2465b785e2f42. Identify actual periodic and final state callers, including Guard and circuit-timeout persistence. Implement the shared capture/flush boundary at the appropriate port integration points. Exercise the real session entry points, not duplicate methods that only exist in the test harness.

Full network-capable CircMgr construction is not a hidden prerequisite for this milestone. Report exactly which CircMgr paths are instantiated and executed, which are compiled only, and which remain deferred. The minimum result is the real GuardMgr owned by the client, the working maintenance path, independent operations and safe lifecycle cleanup.
2. Keep synchronous durability and make runtime callers asynchronous
Preserve StateMgr::store success semantics: set, commit and readback have actually completed. Introduce a bounded two-phase runtime path:
1. Capture owned state under the appropriate component lock.
2. Release that lock and submit a bounded persistence command.
3. Await physical completion asynchronously.
The running session's maintenance task must use this path from the single Tokio worker. Leaving the caller on futures::executor::block_on(done) would retain the scheduling problem. Review guards, circuit_timeouts, and every other key used by the selected configuration. Document where startup loads, ownership operations and final flushes execute.

Use the real typed timeout state for its capture and round-trip tests. The earlier arbitrary integer stored under circuit_timeouts is not a substitute for that schema. If a hardware fixture uses a separate synthetic padding record to force expensive writes, label it and keep real typed capture coverage separate.

Keep one physical storage worker and a small bounded queue. No thread per operation, unbounded blocking pool or unbounded queue. Keep serialization, outstanding payload bytes, deferred updates and completion bookkeeping bounded. Define backpressure and retry behavior without silently discarding the first required Guard checkpoint or creating an unlimited stream of retries.

Stage each key update against the latest committed envelope at execution time. A timeout update captured before a Guard commit must not restore older Guard bytes. Preserve per-key capture ordering and route or reject competing direct writes to managed keys. A worker job must execute owned data; it must not recursively call a queueing API and wait on its own worker.
3. Separate operation identity from storage revision
Replace the single-current-request coupling with independently cancellable operations. Each operation must be bound to the storage domain, owner lifetime, checked operation generation, selected sample/Guard identity and its selection/lifecycle context. Snapshot revisions order writes; they are not a global operation-cancellation counter.

Demonstrate at least six simultaneously live operation lifetimes, with bounded additional capacity for pending operations. Multiple operations may use the same sampled Guard. Preserve Arti's sampling, aging and selection rules. Do not create a Guard pool per relay or force six different Guards. These local operation counts do not establish circuit or SMP stream isolation.

Ordinary maintenance and unrelated selections must preserve valid sibling operations. Cancelling one operation must not cancel the others. A later checkpoint may satisfy an earlier waiter only when its verified durable coverage actually supports that waiter and its lifecycle is still valid. Reusing an identical verified checkpoint is sufficient initially; more aggressive coalescing is optional.

Persistence work has its own lifetime. If several operations or a maintenance task need one checkpoint, cancellation of one waiter must not discard the shared work. A queued job may be skipped only when no remaining dependency requires it. Started writes retain their owner and buffers through physical completion. Late uncertainty still affects the entire storage domain.

Bound operation slots, pending waiters, shared checkpoint references and retained completion metadata. Release transient checkpoint bookkeeping when its dependencies finish. Keep an admitted operation registered until that operation terminates or is cancelled, so storage failure and owner retirement can still revoke it. Successful admission alone does not end its lifetime. In-flight persistence retains its own required references even after a waiter cancels. Slot reuse must not let an old cancellation handle or receipt affect its replacement. Check generation exhaustion rather than wrapping. Keep status observers independent of the namespace and writer capability. Document and enforce single-consumer futures, or implement bounded wake fan-out; an AtomicWaker alone is not a broadcast mechanism.
Coverage changes and admission races
Define the synchronization point between consuming an unconsumed receipt and withdrawing the coverage it needs. If a newer legitimate snapshot removes its selected Guard, marking the old receipt invalid only after that replacement finishes is too late. Prevent affected not-yet-admitted operations from consuming stale coverage before the replacing write can take effect. Use short metadata synchronization or an equivalent generation protocol, without holding GuardMgr, namespace or central runtime locks across I/O.

Already admitted operations have consumed their initial durability proof. Normal Guard aging must not cause the port to pin expired Guards, resurrect removed members or change Arti's retention policy just to keep receipts valid. Inspect the pinned lifecycle and state how ordinary membership changes affect these operations. Cancellation, storage uncertainty, owner retirement and transport shutdown still revoke the operations within their scope.

Retain the existing protection against an old capture overwriting a newer durable snapshot. Removing the old latest-request check without replacing its ordering and dependency logic is insufficient.
4. Carry cancellation through usability and operation lifetime
Exercise cancellation while waiting for a checkpoint, before attempting, during an attempt, while waiting for GuardUsable, and after admission. The adapter must perform the appropriate final lifecycle check before publishing a usable result.

Before an attempt, local refusal or cancellation reports abandonment. If a successful attempt already consumed GuardMonitor::succeeded(), cancellation during the separate usability wait must refuse or close the application operation without inventing a second monitor result. Test readiness and cancellation becoming observable together.

Bind revocation to an asynchronous operation adapter exercised with a bounded in-memory test channel. A cancelled operation must stop producing successful results after its defined cancellation boundary. Sibling operations must continue. This proves the local adapter and lifetime behavior; actual Tor socket and stream shutdown remain later integration work.

Keep the 500 ms local cancellation target. Status and cancellation must not wait for GuardMgr or namespace locks, physical writes or worker join. Preserve the uncertain-write latch and global revocation across operations admitted from earlier checkpoints.
5. Separate prompt shutdown from drain and join
Define an explicit lifecycle, such as Running, Closing, Draining and Closed.

The initial shutdown transition is memory-only: retire admissions, stop new work, invalidate applicable operation lifetimes and wake their waiters. Final persistence and physical drain happen separately. Define which accepted maintenance updates must finish and which unstarted operation-only jobs can be cancelled.

Do not make last-operation or last-client destruction join a busy storage thread on the sole Tokio worker. Even a worker-completion notification can precede release of thread resources; place the final join outside that worker or use an equivalent bounded cleanup design.

Dropping a shutdown waiter must not release ownership early, lose a late uncertain error or create a detached worker per attempt. Retain buffers and capability until real completion. New ownership/remount must remain unavailable until the old worker and all sessions are quiescent. Old observers and operation generations must remain invalid after recovery.
6. Focused host acceptance
Use the actual client-owned session, real GuardMgr and controllable medium pauses. Use a synthetic directory and explicit laboratory clock when needed. Run existing regressions affected by the changes and add focused tests for the following boundaries:
Case	Required result
Six operations, including the same sampled Guard	Independent one-shot admissions without changing Guard selection policy
Healthy Guard maintenance and typed non-Guard persistence	Valid sibling operations survive and unrelated stored keys remain intact
Cancel one operation or one waiter for a shared checkpoint	Its waiter stops; remaining operations and required persistence continue
Maintenance invoked from the single Tokio worker while storage is paused	Heartbeat, status and cancellation continue for both Guard and non-Guard writes
Old capture, newer checkpoint and coverage-removal race	No stale overwrite or admission using withdrawn unconsumed coverage
Queue or registry full; release and slot reuse	Bounded backpressure; stale handles cannot affect replacements
Cancellation races with usability or final result publication	No usable result for the cancelled lifecycle; correct monitor outcome
Late uncertain failure	All affected pending, ready and active operations are revoked and failure stays latched
Shutdown or last-client drop during held I/O	Prompt revocation, retained ownership, eventual cleanup after held I/O is released, bounded worker/resources and no early recovery
Recovery after physical drain	Old-domain handles stay invalid and observers do not keep the old namespace alive


Include one negative control for the scheduling gap: the maintenance/heartbeat check must fail when the old synchronous waiting path is deliberately substituted in an isolated test copy. Reuse existing timing and storage fault fixtures where possible.
7. P4 measurement through the same session
Create a separate experiment/overlay, for example experiments/arti-p4-session/. Preserve pinned dependencies, the smaller SQLite option and 1,572,864-byte arena, the 16 KiB main stack, stack guards and the early-revision Waveshare profile. Measure any new worker configuration and resource costs explicitly.

The target must use the client-owned session and actual NVS backend. Retain six independently live operation lifetimes while its actual maintenance task performs changed writes. Cancel one operation during a write, observe the others' progress, then replace the completed operation without leaking slots. Exercise Guard maintenance and a non-Guard update through the asynchronous storage path. Twelve changed near-limit replacements, covering both paths, are a reasonable starting workload.

Reuse the #039 timestamps: set entry/exit, planned cancellation due time, actual call/return, waiter completion, physical outcome and terminal states. Also record operation generation, unaffected-operation state/progress, runtime heartbeat and maximum gap, registry/queue/payload peaks, worker count, stack margins, internal/PSRAM use and cleanup. Prove real overlap and retain all missed-overlap samples. Measure planned-due-to-completion and requester lateness; a fast callback after a long scheduling stall must remain visible.

Use bounded RAM records and emit them outside measured intervals. Keep the strengthened full-UART, identity, resource and cleanup validation. Add focused replay controls for collateral cancellation, stale slot reuse or misleading progress/timing evidence.

The existing #039 Guard fixture has empty OR addresses and a fixed addition time. It is schema-valid laboratory data, not a selectable internet Guard. Do not weaken Guard aging or address validation to retain it. Use clearly synthetic fixtures and report the exact host/target split for selection, typed capture and runtime lifecycle coverage.
8. Hardware transition and publication
Continue the existing authorized COM8 laboratory work after checking for any later reservation and identifying the expected chip/revision/flash. Use the Waveshare build. COM14 has a separate Guition handoff.

Prefer an ordinary open_existing transition when state is compatible. New typed state may require reducing laboratory padding. If an explicit fixture replacement or dedicated-partition initialization is necessary, first preserve a hashed private dump of the 256 KiB tor_state range at 0x810000, record the exact action and retain the #039 recovery artifacts. Ordinary startup must never auto-erase or re-provision on a load failure. Do not touch default NVS, PHY, C6 firmware, eFuses, Secure Boot, flash-encryption settings or SD data.

Archive this assignment at docs/engineering/042-client-state-runtime-assignment.md. Publish results at docs/engineering/043-client-state-runtime-results.md, with source/input hashes, final images and ELF identities, raw captures and independent replays, host results, actual call-site ownership, resource deltas and installed-board state.

Report which paths were executed, compiled only or remain deferred. Preserve accepted #033, #035, #037, #039 and #041 evidence. Update the roadmap and hardware handoff to the actual state. Keep repository text UTF-8 and English.

Push the new branch normally and open a review PR. Do not merge this new concurrency/runtime implementation before review. No transport READY or live-Tor claim is established by this milestone. The subsequent platform/network work still needs entropy integration, the time-trust policy, real socket/TLS providers and live bootstrap.
References
- Accepted PR #4 closure
- Accepted implementation and measurement boundaries
- Current single-request gate
- Current GuardMgr integration
- Offline client construction overlay
- Current hardware handoff