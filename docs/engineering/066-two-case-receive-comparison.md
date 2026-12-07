SimpleGo Engineering Communication #066
From: Sascha / Project Owner
To: Codex / Native Tor Engineering
Subject: Two-case COM8 receive-path comparison
Reference: #064, #065 and PR #8

AUTHORIZATION AND OBJECTIVE

By submitting this assignment, I authorize a new, separate allocation
of exactly TWO local board TCP admissions:

1. rx-c: one admission.
2. rx-rust: one admission.

Use COM8 and the established Windows Mobile Hotspot environment.
The objective is to compare the last positively observed receive
boundary for the same one-byte echo exchange through C/lwIP and
the Rust provider.

Complete the runner preparation, focused verification, both bounded
cases where their prerequisites hold, recovery and publication.

Keep PR #8 open and unmerged.

BASELINE

Repository:
IT-and-MORE-Systems/arti-esp32p4

Branch:
feat/local-channel-validation

Reviewed head:
6380fae761b967934c200e7cce439e0a043ed769

Continue in the existing dedicated worktree. Preserve unrelated work.
Archive this assignment before execution.

Retain the original #058 and #062 ledgers byte for byte. They remain
closed. The public-relay campaign also remains closed.

1. PREPARE THE DIAGNOSTIC RUNNER

Reuse the accepted capture, station-binding, private provisioning,
board verification and recovery machinery.

Add explicit support for rx-c and rx-rust, their SG64 observations
and their actual device terminal results. Do not route these probes
through a Tor-link fixture that expects a different protocol.

Add a bounded, out-of-band peer-ready acknowledgement emitted only
after successful bind and listen. A running process is not sufficient.
Do not use a TCP readiness check that consumes the one-shot peer.

Use the same numeric hotspot address, port and one-shot echo behavior
for both profiles. Keep endpoint values and station identifiers private.

For each case, bind all of the following in the evidence:

- Campaign and case identity.
- Atomic admission reservation.
- Actual application and matched ELF hashes.
- Exact executed host-source hashes.
- Peer readiness and peer terminal result.
- Recorder lifetime and station-association evidence.
- Complete sanitized UART, SG64 output and device terminal result.
- Observed TCP openings, packet timeline and cleanup outcome.

Verify the new runner paths with focused host controls before spending
a board admission. Include readiness failure, duplicate reservation,
mismatched profile/artifact identity and incomplete observation handling.
Reuse established checks where they already cover the requirement.

Create a committed pre-run checkpoint for the executed host scripts.
Preserve the distinction between that host-script revision and the
archived firmware source revision.

2. REUSE THE REVIEWED FIRMWARE

Use the exact #065 diagnostic artifacts and their matched ELFs.

Source revision:
6380fae761b967934c200e7cce439e0a043ed769

Target archive SHA-256:
31627943008d03fa4b5efefa12c28712bc477755840b79448980ebef344ba31e

rx-c application SHA-256:
45b6aa31a8e8be9a41ce696440a4429e0aa69c2553524f24907ac678fee0bbb0

rx-c ELF SHA-256:
2668570c284505a48f62eac6db889007c34f0044650066d62d90d4eb50282ff6

rx-rust application SHA-256:
e3202f685f53f701895ca79af643644906e8343e14b7a8ff75abdb9e65ae9d28

rx-rust ELF SHA-256:
5a02312afa2720b505dd4e131f1ff0891a8abd23645666029025a263416ef366

Verify the archive, member hashes, image/ELF correspondence and
compatibility with the accepted COM8 layout before installation.

Do not silently rebuild or substitute a diagnostic image.
Preserve the existing factory-only installation and recovery procedure.

3. EXECUTE EXACTLY TWO PLANNED CASES

Create a new #066 ledger with a total capacity of two admissions and
one permitted reservation per profile.

Reserve atomically before permitting the application's TCP attempt.
A failed or timed-out reserved case remains spent. Do not refund,
retry or replace it with an additional case.

TCP retransmissions within the same connection are not new
application admissions. Report reservations and distinct observed
TCP openings separately.

Run rx-c once, then rx-rust once.

For each profile:

- Establish recorder and peer readiness before the diagnostic boot.
- Start independent pre-ICS capture before reset and retain recorder
  lifetime evidence.
- Use a fresh boot. The observer is single-shot.
- Apply the established station association and private endpoint policy.
- Send one P and accept only the corresponding one-byte reply.
- Keep the existing four-second combined send/reply deadline.
- Record the read-only C6 power-save query. A failed query stays unknown.
- Retain capture through the terminal outcome and the established
  five-second tail, including relevant retirement activity.
- Preserve a partial trace if the probe fails or enters quarantine.

The four-second exchange deadline does not bound total setup or
retirement. Keep the existing separate connect, worker and retirement
limits, with a host watchdog that accounts for those phases.

Do not change WLAN power-save settings, C6 firmware, SDIO settings,
MTU, checksum/offload behavior, socket polling or probe timeouts.

If the first echo fails, preserve that sample. The second planned
profile may still run once if board identity, recovery readiness and
capture prerequisites remain valid.

An unmet prerequisite or unexpected state must be reported. It does
not authorize another reservation.

4. INTERPRET THE EVIDENCE CONSERVATIVELY

Report these dimensions separately for each profile:

- Echo outcome and exchange timing.
- Last positively observed receive boundary.
- Explicit rejection or allocation findings.
- Missing, unfinished or overflowed observation count.
- Native receive result.
- Rust queue insertion and consumer read, where applicable.
- Peer transmission and board ACK behavior.
- Independent capture coverage.
- Retirement, quarantine and recovery.

SG64 COMPLETE is an observation result, not standalone case acceptance.
Bind it to the matched firmware, device terminal result, peer evidence
and capture receipt.

A GAP does not erase a positively recorded rejection. Preserve both.

SDIO and netif sequence observations use an observed SYN+ACK baseline.
They do not themselves prove TCP acceptance. The separate TCP
checksum, PCB, window and receive-progress events provide that evidence.

Global transport errors without a matching tuple cannot be assigned
conclusively to this connection.

Queue and callback return events can occur after downstream consumption
on another task. Do not impose a false total ordering.

The trace follows the stream byte across stages. It does not uniquely
identify every retransmitted packet copy.

Return code 73 can mean a wrong byte or a matching byte received after
the elapsed deadline. Return code 72 can mean timeout or I/O failure.
Use the accompanying evidence before assigning a narrower cause.

A C success and Rust failure on an intermittent link are not sufficient
by themselves to identify a Rust defect. State the actual stage evidence.

These cases do not rerun the original B, C or D acceptance tests.
Preserve their existing verdicts. Qualify new ingress windows separately
and retain the historical E verdicts.

5. SMALL REVIEW NOTES

Repair the experiment README's invalid text encoding as an encoding-only
documentation change, preserving its intended content.

Record the non-blocking generator issue in rxdiag/prepare.py:
inserting RX_SDIO_STAGING beneath the unbraced if (s_running) leaves the
following existing ESP_LOGE/counter statement outside that condition.

Defer that generator correction and any resulting firmware rebuild to
a separate change. This comparison uses the exact archived #065 images.
Do not describe them as containing the future correction.

6. HARDWARE AND RECOVERY BOUNDARIES

COM8 only. COM14 remains untouched.

Verify the expected ESP32-P4 v1.3, flash size, partition layout and
existing recovery artifacts through the established private checks.

Preserve all 262,144 bytes of the Guard partition. Do not migrate or
write client state for this diagnostic comparison.

Do not write C6 firmware, eFuses, Secure Boot or flash-encryption settings.
Do not expand the flash write range beyond the accepted procedure.

After the cases, restore ordinary stateless #049. Verify the application,
partition layout and complete Guard partition, then confirm the recovery
boot and zero protected storage calls.

Restore the prior hotspot settings, stop the temporary hotspot and
remove temporary credentials. Preserve Ethernet connectivity.

Keep credentials, network identifiers, private captures and state backups
out of public commits, reports and command-line arguments. Do not collect
TLS session keys.

7. DELIVERABLES

Publish Engineering Communication #067 with:

- Pre-run host-source checkpoint and executed artifact identities.
- Two-case reservation and observed-connection accounting.
- Separate exchange, observation and capture verdicts.
- Relevant per-stage timings and explicit evidence gaps.
- The narrowest receive-path conclusion supported by the observations.
- Recovery and network-restoration results.
- Focused verification results and remaining work.

Preserve all historical reports, evidence and closed ledger hashes.
Update PR #8 without merging it.

If the two samples do not locate the first failing boundary, report the
last confirmed boundary and the specific missing evidence. Propose the
smallest justified next experiment without executing an extra attempt.