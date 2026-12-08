SimpleGo Engineering Communication #062
From: Sascha / Project Owner
To: Codex / Native Tor Implementation
Technical review: ChatGPT / Native Tor Engineering
Reference: #058, #060, #061, PR #8

Title: Seven-admission COM8 hardware qualification

Authorization

By submitting this assignment, I authorize the five COM8 test cases
listed below and a separate allocation of at most seven additional
local board-to-fixture TCP admissions.

This includes the required COM8 resets, verified laboratory application
installation, temporary Windows Mobile Hotspot session, private traffic
capture and restoration of the accepted #049 application.

The completed #058 campaign remains closed with ten spent admissions.
The public-relay campaign remains closed.
COM14 is outside this assignment.

Continue in the existing chat, worktree and branch:
feat/local-channel-validation

Reviewed candidate:
3bf83ec92c1932e62dcf90f33d0839e3ac19e587

Keep PR #8 open and unmerged.
Use English for code, documentation and reports.

1. Enforce the new allocation before device execution

Create a distinct #062 campaign identity and private ledger.
Preserve the completed #058 ledger byte for byte.

Bind the new allocation to this exact allowed-case map:

cold: 0
identity: 1
channel-loss: 2
held: 2
linger: 2

Total ceiling: 7.

The current runner still contains the original ten-admission ceiling
and original case set. Make the minimal changes needed to enforce
the new allocation.

Requirements:
- Reject unallocated cases, including positive and pending-loss.
- Reserve a complete case atomically before provisioning.
- Charge both reconnect or stress connections together.
- Failed or interrupted reservations remain spent.
- Each approved case may be executed once.
- Preserve the existing backoff.
- Never initialize, migrate or reset the completed #058 ledger.
- Do not silently replenish the new ledger or retry a spent case.
- Bind the allocation identifier, ceiling and allowed cases into
  the campaign and per-case manifests.

Add focused controls for an unallocated case, duplicate reservation,
concurrent reservation and attempted allocation overflow.

Keep historical analysis compatible with the original read-only
ledger. Do not rewrite old receipts to the new schema.

Archive this assignment and commit the required runner changes before
the first device run. Record the exact source revision and raw executed
host-file hashes, including actual checkout line endings.

No firmware rebuild is required solely for this ledger change.

2. Use the reviewed artifacts

Canonical cold, identity and channel-loss cases:
Use the accepted matched #055 channel artifacts.

Canonical app SHA-256:
7205513893f128789243d7b5bb11eb60978e54ac74305a3fec24dcb6a0e0af11

Canonical ELF SHA-256:
6266bc5d5d350a4a56a2dd6dc04df953871755dd2f6f412cc24c93290b3ab525

Held and linger cases:
Use review-060/targets.zip and review-060/artifacts.json.

Candidate archive SHA-256:
dfc737490420a527ad73dc404a2518c931da91c0ae6e4b239b29d6b8a3e75dba

Held app SHA-256:
aba38b79fbc535d471b78e4fe1dfe2daab47c408ea61bd6b21a15212c45d6aad

Held ELF SHA-256:
ffe9e0f7aec412ad769af0b3762c6e0a57f834faa5c7aaf44d5db624c1c6be8f

Linger app SHA-256:
3b6eaddc171d58395d3a589dc5784ccacf31c426e2d6a8dffc4382aabc48b7f8

Linger ELF SHA-256:
60a3636c7e0ba2a7c72d200e7eeb43d509b008be14499cb5fad438c6cbb58a91

Verify archive, configuration, application, ELF and profile bindings
before installation. Reuse accepted build evidence where unchanged.

Do not mix the original #058 stress images with the #060 candidates.
Do not change timing thresholds or firmware behavior during the
campaign to turn a failed result into a pass.

3. Preflight and capture

Identify the expected Waveshare ESP32-P4 v1.3 on COM8.
Verify the accepted partition layout, installed application and all
262,144 protected Guard bytes using the established procedure.

The last accepted installed state is ordinary stateless #049.
Resolve any unexpected state before writing.

Use the Ethernet-connected Windows host and a temporary private
2.4 GHz Mobile Hotspot. Keep the board on its C6 WLAN underlay.

Preserve prior hotspot settings and the existing WLAN credentials.
Use separate temporary credentials and RAM-only UART provisioning.
Discover the actual hotspot interface and numerical IPv4 endpoint.
Use the reviewed observed-station validation policy.

Arm unfiltered capture on the selected pre-ICS Wi-Fi Direct interface
before the relevant board reset and association.

Record:
- Exact capture tool, interface and source identities privately.
- Recorder creation and completed exit times.
- Paired wall and monotonic phase samples.
- Capture readiness, provisioning boot, device terminal result,
  observation tail and completed stop.
- Original packet file, drop counters and complete frame lengths.
- Contemporaneous station-history digest.
- Final peer observations and their receipt binding.

Maintain coverage through reconnect and retirement or quarantine,
followed by the bounded observation tail.

A host timeout is not a device terminal result.
Missing coverage or timing evidence remains INCONCLUSIVE.

Run the cold-clock case first. If it cannot qualify the recording and
station-history path, stop before spending application admissions.
Preserve the failed attempt and report the concrete prerequisite.

4. Execute the five approved cases

Cold, zero admissions:
Require cold-clock denial, zero application TCP openings, a genuine
device terminal result, qualified recording interval and station
association evidence.

Identity, one admission:
Require the correct observed station, completed TLS, Tor certificate
offer, device rejection of the deliberately wrong expected identity,
and closure before client NETINFO.
A station-admission or generic connection failure is not a successful
identity-negative test.

Channel-loss, two admissions:
Require authentication and NETINFO on the first session, evidenced
station loss, proper ownership retirement, a new station generation,
and authenticated replacement with NETINFO.

The fixture must serve the replacement even when the first server
socket does not promptly receive EOF. Preserve the reviewed
device-loss plus independent station-departure qualification.

Held, two admissions:
Pre-establish and validate the unrelated progress connection.
Start the stressed diagnostic on the second connection.
Measure a fresh exchange on the first connection while the stressed
owner remains charged.

Require:
- Scheduled and actual cancellation-to-ABI-return within 500 ms.
- Preserved ownership after the short retirement timeout.
- Denied diagnostic readmission.
- Heartbeat advancement.
- Fresh measured echo within 450 ms and before owner release.
- Successful retirement and zero remaining owners.

Linger, two admissions:
Require the same responsiveness evidence, plus the same-worker
native semaphore wait, deferred close and successful close exit.

The measured echo must occur within the recorded native wait:
wait_enter <= scheduled cancellation <= echo completion
             < wait_exit <= close exit.

Retain the declared three-second positive-linger test policy.
Do not generalize this result to natural stalls of canonical teardown.

Record phase-specific outcomes even when a test fails.
If the native wait is not stimulated, report NOT_STIMULATED.

5. Evaluate independent dimensions

For each case report:
- Device and matched-UART result.
- Peer protocol result.
- Recording interval and association coverage.
- Observed traffic-policy violations.
- Reserved and observed TCP admissions.
- Peer corroboration.
- Cancellation, heartbeat, echo and retirement measurements.
- Relevant memory and allocation-failure counters.

A top-level policy PASS alone is not application acceptance.

A known prohibited packet remains a finding even when other coverage
is incomplete. Absence of prohibited traffic requires qualified
recording and attribution.

Count retransmissions and duplicate capture observations once.

Preserve all original #059 and #061 verdicts. New evidence applies
to the new #062 cases; it does not retroactively qualify old captures
or establish new results for cases not rerun.

6. Recovery and privacy

Use the established install, readback, capture and recovery procedure.

Restore ordinary stateless #049 at completion or recoverable failure.
Verify the installed application, accepted layout and all 262,144
protected Guard bytes. Confirm the recovery boot and zero storage calls.

Preserve C6 firmware, eFuses, Secure Boot and flash-encryption settings.
Leave COM14 untouched.

Stop the temporary hotspot, restore prior settings and remove temporary
credentials. Keep Ethernet active.

Keep raw captures, addresses, station mappings, keys and credentials
private. Publish only allowlisted roles, counts, durations, hashes and
scoped results. Run the existing publication privacy checks.

7. Completion

Archive:
docs/engineering/062-seven-admission-hardware.md

Publish:
docs/engineering/063-seven-admission-results.md

Include:
- Exact execution source and artifact identities.
- Five-case result matrix with separate acceptance dimensions.
- Spent and remaining admission counts.
- Scoped B/C/D/E conclusions.
- Sanitized evidence, matched replays and resource measurements.
- Final COM8 recovery and network-restoration state.
- Any remaining concrete blocker.

Reuse unchanged accepted tests instead of repeating broad suites.

Push the existing branch and update PR #8.
Leave the PR unmerged.

Stop after the approved cases or an unresolved prerequisite.
Do not extend the allocation, contact public relays, enable Tor
bootstrap/circuits, or activate the Messenger transport under this task.