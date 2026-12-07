SimpleGo Engineering Communication #034
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Implement durable client and Guard state with a dedicated NVS backend
Routing and deliverable
Setting	Instruction
Project	SimpleGo Tor / SimpleGo Native Tor
Chat	New Codex chat: Native Tor #034 · Durable client state
Model	GPT-6.2 Astra
Reasoning effort	High
Repository	IT-and-MORE-Systems/arti-esp32p4
Accepted baseline	24f11fee7ac1561dfcc9a9e8e2d3ca45d15a67d0, regular merge of PR #2
Branch	feat/durable-client-state
Worktree	A new dedicated worktree, for example C:/Projects/SimpleGo/arti-esp32p4-state
Result	Working persistence implementation, host failure/restart tests, complete P4 image, focused COM8 restart evidence, Engineering Communication #035 and a review PR
Language	English in source, documentation and reports; German in conversation with Sascha


Implement this milestone. Do not stop after a feasibility document. Reuse the pinned dependencies, existing laboratory caches and accepted evidence. Preserve other worktrees and the tested history.
Accepted starting point
The opt-in SQLite candidate passed the COM8 hardware workload and independent capture replay. Its installed application is 2,277,248 bytes, SHA-256 910a585860403ef55e9c0095d6ba438b756828360b4f0c8ca6564cf100472576; its ELF SHA-256 is 1d6594757a8e9274dfff48001be79faf98c7a51a04ef441e9761d4af307de74f. Preserve the original artifacts and report #033.

Use the smaller SQLite option explicitly for the new laboratory. Keep the 16 KiB main stack, hardware guard, FreeRTOS canary, 1,572,864-byte SQLite arena and offline network denial. Keep historical volatile profiles reproducible and selectable. Their completed hardware acceptance need not be repeated.

The current DeviceStateMgr stores state in a process-global RAM namespace. Reopening it in the same process does not demonstrate durability. The specialized offline constructor also does not instantiate the live Guard manager.
1. Confirm the pinned Arti contract
Read the prepared source at Arti 1feb307b60d84e6e87d5477728d2465b785e2f42 before editing. Confirm StateMgr, StorageHandle, GuardMgr load/store paths and circuit-manager persistence behavior. Record the exact source locations.

Official current Arti documentation uses the keys guards and circuit_timeouts and shows missing Guard state becoming a default sample. It also shows a periodic updater whose write errors can terminate the updater without demonstrating that network traffic stops. These details must be checked against the pinned local tree, not assumed from unversioned documentation.

Keep Arti's generic serialization/ownership contract. Add a narrow byte-storage boundary beneath it; do not introduce a new SimpleGo public ABI or implement guard selection yourself.

A successful durable store() must mean that the backend persistence operation has completed successfully. It must not merely queue a RAM update.
2. Implement a bounded NVS snapshot backend
Use the pinned ESP-IDF NVS component in a dedicated partition. The private directory SQLite cache remains volatile. This milestone does not require SD or FatFS.

Store the owned namespace's key/value contents and format metadata as one bounded, versioned NVS blob. Preserve Arti key names within the blob instead of shortening them to fit NVS key limits. Define an envelope with format identity, namespace identity, explicit sizes and consistency validation. Reject invalid lengths, duplicate keys, unsupported formats and malformed data before unbounded allocation or publication.

Keep serialized per-key values opaque to the backend. Preserve required unknown-field behavior in the actual Arti serializer. Use a deterministic representation so an unchanged state does not create needless flash writes. Do not increment generation metadata on every unchanged store merely to make the bytes different.

The existing laboratory bounds are 64-byte keys, 16 KiB per object, 64 KiB aggregate committed key/value bytes and 64 keys. Start from those bounds and measure actual Guard-state size. They are not established production capacity. If a representative upstream Guard sample needs a larger bound, make the smallest explicit, tested adjustment and report its resource cost. Never truncate Guard state, discard required fields or change Arti's sampling rules to fit a limit. Bound the complete snapshot envelope and temporary serialization copies separately.
Partition layout
The current default NVS partition is only 24 KiB. Leave it and phy_init separate from Tor state.

For this laboratory, a 256 KiB tor_state partition beginning at 0x410000, after the existing 4 MiB factory application, is the initial sizing candidate. Verify alignment, capacity and non-overlap with the generated partition table. Justify the size through near-limit replacement and repeated-write tests; adjust it if the actual bounded format requires more space.

Preserve the accepted bootloader, partition-table and application offsets. Apply the new partition layout only to the new experiment. This is not a partition change for the SimpleGo phone.
Persistence and error semantics
At the pinned ESP-IDF revision, blob writes begin in nvs_set_blob(); nvs_commit() currently performs no additional write. Call commit as required by the API, but do not treat it as an atomic transaction spanning multiple NVS keys.

Stage and validate a replacement, perform the NVS write/commit sequence, and verify bounded readback before publishing the replacement as the in-memory committed state. Preserve ownership throughout the operation and recheck it after any serialization outside the ownership lock.

Some failures can occur after new bytes have reached flash. In particular, ESP_ERR_NVS_REMOVE_FAILED can leave recovery to finish an update. Therefore:
- Distinguish failures before any durable mutation from errors with uncertain completion.
- Validation, serialization, capacity and ownership rejections before any backend mutation must leave the previous committed snapshot and healthy readers usable.
- Return ambiguous durable-write/commit/readback errors and latch the namespace's unusable/uncertain state across its managers and handles. Detected corruption must also make the affected state unusable.
- Do not allow another writer to continue from a stale RAM snapshot.
- Require explicit reopen/recovery and validation before normal use resumes.
- Recovery may yield a complete old or complete new snapshot when that is permitted by the backend semantics. Partial or mixed state must never be accepted.
Preserve exclusive owner acquisition, clone/handle lifetimes, read-only behavior, and ownership rechecking during serialization. Independently opening the same physical partition/namespace must not create independent ownership islands. NVS's API mutex is not the application-level ownership token.
3. Separate first provisioning from ordinary startup
Provide an explicit laboratory provisioning operation and an ordinary open_existing path.

Ordinary startup must fail for a missing snapshot, unreadable partition, corruption or incompatible format. It must never automatically erase, initialize empty state, downgrade to volatile state, or translate those errors into a missing optional Arti key. Avoid the ESP-IDF example pattern that erases NVS after NO_FREE_PAGES or NEW_VERSION_FOUND.

Within a valid, deliberately provisioned namespace, an optional Arti key may legitimately be absent. Preserve that distinction. Once Guard state has been written, missing or malformed durable state must not silently become a new Guard sample.

A checksum is consistency checking, not authenticity. A generation counter alone does not prevent restoration of an older valid snapshot. Explicitly document that this milestone provides neither confidentiality against flash reading nor physical rollback/erasure resistance. A completely erased partition cannot distinguish first use from state loss without an independent provisioning policy.

Expose a small internal storage-health/error contract for the future online lifecycle. Preserve the current offline typestate. Before later network activation, the integration must enforce the initial Guard-state commit timing and storage failure behavior; a periodic log message is not a sufficient readiness or shutdown gate. Record that next integration obligation rather than claiming it is implemented by this offline task.
4. Prove real Guard-state recovery and failure behavior
Use existing tests where they cover the same implementation. Add focused tests for the new durability boundary.
Real Guard manager restart
Adapt the pinned upstream GuardMgr test pattern using a synthetic directory and offline test runtime:
1. Select and confirm a Guard using the real GuardMgr, including its asynchronous status updates.
2. Persist through the actual Guard persistence method and the new state manager.
3. Destroy all clients, managers, handles and volatile backend state.
4. Reopen persisted bytes, preferably in a fresh host process.
5. Reconstruct the real GuardMgr and confirm the same relevant relay identities and persisted state.
A hand-written JSON round trip or reopening the old process-global namespace is insufficient. Verify the corruption path also reaches the actual GuardMgr as an error. Keep test directory fixtures out of normal target dependencies where possible.
Targeted failure matrix
Cover:
- Independent ownership contention and retention through cloned storage handles.
- Serialization failure, capacity rejection and ownership transfer during serialization.
- Missing, truncated, corrupt, duplicate-key and unsupported-format snapshots.
- Failed writes before mutation, failures after a complete new value has reached the backing store, commit/readback failures and recovery.
- Failure-latch behavior across independent handles to the same namespace.
- Near-limit snapshot replacement, enough repeated writes to exercise reclamation, and unchanged-state write avoidance.
State the assumptions of the host fault model. A mock that simply implements perfect atomic writes is not evidence that real NVS has that behavior. Use the pinned NVS host tests/emulator where practical to exercise actual blob update/recovery; otherwise distinguish adapter tests from NVS implementation evidence.

Run the existing constructor/ownership and offline-denial regressions affected by the new integration. Do not repeat unrelated SQLite suites solely because a new branch exists.
5. Produce and exercise the real P4 implementation
Create a separate experiment/overlay, for example experiments/arti-p4-state/, with prepare/build/test commands and exact additional provenance. Keep the accepted patch chain and original digests intact. Preserve pinned compiler and dependency revisions; record any necessary feature/lockfile edge without opportunistic upgrades.

Link the actual NVS driver and durable state path into a complete early-revision Waveshare P4 image. Keep the existing entropy and offline-provider boundaries. Confirm the constructor uses the intended backend; an unused archive member is not integration evidence.

Measure app/section sizes and the new state-storage costs relative to the accepted candidate where comparable. Account for NVS bookkeeping, complete snapshot/staging buffers, serialization peaks, stack, operation durations and flash-write frequency. Use supported PSRAM placement where appropriate and report actual placement; do not hide unbounded internal allocation or silently remove failure handling to fit a budget.
Focused COM8 restart test
This continues Sascha's existing full P4 laboratory authorization on COM8. Verify ESP32-P4 v1.3 and 32 MiB flash before writing. Respect any later explicit board reservation. COM14, C6 firmware, eFuses, Secure Boot and flash-encryption settings remain outside scope.

Use an explicit provisioning/write phase and a separate reopen/read phase. Firmware image variants are acceptable if the reader write preserves the state partition. Do not make a missing blob automatically invoke provisioning.

Demonstrate that committed synthetic client/Guard-state bytes survive a real P4 reset and are loaded without reseeding from compiled fixtures. The target should exercise the actual durable constructor path. The full GuardMgr semantic test may remain a host test if target fixture support would unnecessarily enlarge the image; document that distinction.

Capture board/image identity, state-operation verdicts, reset boundaries, storage-health status and resource measurements. Use synthetic data and report no real keys, Wi-Fi credentials, Guard/server addresses or state payloads.

Normal reset testing and host fault injection are different evidence from physical power interruption. If no controlled power-cut test is available, mark it as unperformed and complete the authorized implementation and reset work. Do not claim exhaustive brownout resilience.
6. Publish the implementation for review
Archive this assignment at docs/engineering/034-durable-state-assignment.md and the result at docs/engineering/035-durable-state-results.md.

The report must identify:
- Source revisions, actual backend and snapshot format, permitted partition/namespace and lifecycle.
- Confirmed pinned Arti load/store/flush call sites.
- Actual Guard-state test coverage, serialized sizes, capacity bounds and owner/error semantics.
- Host results, P4 link identity, focused reset evidence and precise power-loss/rollback limits.
- Incremental resource measurements and any meaningful regression.
- Remaining online lifecycle gates before live Tor operation.
Preserve the installed #033 image as a recovery artifact and keep new evidence separate. Update the roadmap and the stale size-experiment paragraph in INTEGRATION.md to reflect completed #033 work. Publish the new branch normally and open a review PR. Do not merge this persistence implementation before its review.

Finish by reporting what was actually implemented and tested, the installed COM8 image, artifact hashes, evidence locations and the PR link. Do not report a live Tor connection or full phone-budget compliance from this milestone.
Pinned implementation references
- Current volatile state manager
- Offline constructor integration
- Current laboratory partition table
- Pinned NVS set/commit implementation
- Pinned blob update implementation
- Pinned NVS error contract