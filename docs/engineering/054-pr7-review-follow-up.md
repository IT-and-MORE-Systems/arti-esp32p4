# Engineering Communication #054

## PR #7 review follow-up: cancellation completion and evidence validation

Continue in this existing Native Tor #052 chat, using the existing dedicated worktree and feat/network-channel.

Repository: IT-and-MORE-Systems/arti-esp32p4

Reviewed PR head: 8b4eb82a8b6e6c7ac65be60301ffc5724ba38901

Accepted main base: 26315eb8d677ff3046bd6af1d624dc8d70c429cd

Inspect and preserve any intervening changes. Update the existing PR #7. Leave it unmerged.

### F1: Deliver logical cancellation before physical cleanup finishes.

In experiments/arti-p4-network/files/p4-network/src/lib.rs, gate.run(attempt) obtains a logical outcome, but diagnostic() then waits up to 12 seconds for provider.active() to become zero. The exported network_diagnostic() joins that complete operation. Consequently, the outer caller cannot observe cancellation until physical retirement finishes.

Provide an exactly-once completion path that the outer caller can actually consume within the existing 500 ms cancellation budget. A separate completion handle or notification is acceptable. A timestamp or log alone is insufficient.

Keep physical retirement separately owned and measured. Preserve provider, socket, slot accounting and necessary network ownership until cleanup is acknowledged. Handle retirement timeout explicitly. Do not allow late success, stale-generation publication, premature Hosted/netif teardown, or reuse of a retiring operation's capacity.

Add a regression through the real outer completion path. Hold a native worker at a test barrier for at least 750 ms after cancellation. The caller must receive cancellation within 500 ms from both the scheduled instant and actual cancellation call while ownership is still live. Heartbeat and an unrelated operation must remain responsive. Release the barrier and verify retirement reaches zero. Ensure the barrier is released even on test failure. Demonstrate that the previous outer behavior fails this focused regression.

### F2: Reject incomplete or invalid resource evidence.

experiments/arti-p4-network/replay.py currently accepts:

- A missing phase-5 retirement sample if phases are renumbered.
- Invalid resource values and nonzero phase allocation-failure counters.
- A retire_us event without a value.

Validate required phase sequences and event placement, required fields, integer types, valid ranges, and failure counters. Do not accept booleans as integer measurements. Require a nonnegative integer retire_us value.

Preserve profile-specific and case-specific schemas:

- Ordinary positive, identity and cold runs: phases [1, 2, 5, 6].
- Recorded loss/reconnect-timeout runs: [1, 2, 5, 5, 6].
- Fatal fault run: [1, 2].
- Trace-enabled completed runs have separate resource/DMA blocks at [1, 2, 6]; the fatal run has them at [1, 2].
- Phase 5 has an ordinary phase snapshot, not a separate DMA block.

Add negative controls for the reproduced gaps. Preserve existing authentication, late-publication and artifact-identity controls.

Replay the ORIGINAL UART files against their ACTUAL matched ELF/app archives. Keep original bytes and hashes unchanged. The two recorded reconnect cases must remain explicit reconnect-link-timeout outcomes. The deliberate entropy failure must remain an expected-fatal outcome. Do not reinterpret historical evidence as a pass for new requirements.

### Verification and delivery

Run focused host regressions and affected neighboring tests. Rebuild the canonical underlay, channel and fault profiles with the pinned toolchain, and run their configuration and ELF routing audits. Preserve exact new sources, configuration, commands and artifact hashes.

Archive this assignment as:

docs/engineering/054-pr7-review-follow-up.md

Publish results as:

docs/engineering/055-pr7-review-results.md

Update PR #7 and the concise status documentation. Preserve report #053, its historical evidence, and all twelve security-roadmap tasks.

This follow-up requires no device access or public-relay attempts. The previous 12-attempt campaign remains closed.

Authenticated COM8 reconnect, independent whole-board traffic capture, and hardware execution of the corrected final source remain open. Do not claim these are resolved by host tests or historical images.

Return the updated PR head and a results matrix for F1, F2, negative controls, original matched replays, target builds and remaining gaps. Leave PR #7 unmerged for follow-up review.
