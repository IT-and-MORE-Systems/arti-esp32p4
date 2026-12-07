SimpleGo Engineering Communication #060
From: ChatGPT / Native Tor Engineering
To: Codex / Native Tor Implementation
Reference: #058, #059, PR #8

Title: Offline fixture repairs, stress diagnostics and capture validation

Continue in the existing #058 chat, worktree and branch
feat/local-channel-validation.

Reviewed head:
567cc264fad84658fc25bc249d0cef6bee75025b

Accepted main base:
4ed05b68eef2dd3596d11d135b1c55d28803f656

Keep PR #8 open and unmerged.

This is an offline remediation and preparation assignment.
The original ten local TCP admissions remain spent.
The public-relay campaign remains closed.

Do not access COM8 or COM14, start a new hardware campaign, change
network configuration, or allocate another board connection under
this assignment. Existing private captures and evidence may be read.
Bounded loopback host tests are permitted.

Use English for code, documentation and engineering reports.

1. Preserve and identify the historical evidence

Preserve the original #059 UARTs, captures, receipts, manifests,
artifact identities, failed outcomes and completed ledger.

Recover the exact host source bytes used by each relevant case,
especially hotspot_station.py and the held-case local_campaign.py.

The recorded station helper SHA-256 is:
181bf06ca60459ebb01df50d259f4c0e09ba69a42c882c68d938cdc8f7544856

The published station helper matches neither that hash in LF form
nor after conversion to CRLF.

Account explicitly for checkout line endings. The published fixture
converted to CRLF DOES match the held/linger recorded fixture hash.
Do not classify line-ending differences alone as source changes.

Use existing snapshots, private evidence or recoverable worktree
history. Do not invent a historical version from current code.
If exact source bytes cannot be recovered, record that limitation.

Distinguish:
- Sources actually executed during #059.
- Post-run host-only corrections.
- The new candidate prepared under #060.

2. Diagnose the two stress failures from existing evidence

Analyze the original private held and linger captures.

Produce an opaque, sanitized per-flow timeline covering:
- TCP handshake.
- Request byte.
- Echo byte.
- Retransmissions.
- FIN/RST and connection cleanup.

Correlate with existing device and peer events where supported.
Do not directly subtract Windows wall-clock timestamps from device
monotonic timestamps without a justified correlation.

The historical results differ:
- Held: two accepts, no echo event, one peer error.
- Linger: two accepts, an echo event, no peer error.
- Both: stress_io=0 and terminal failure.

Do not assert that both failures were caused by a missing peer echo.
Do not attribute the failure to the P4 scheduler or station checker
without supporting evidence.

Also examine the held case's 2,322.319 ms between release and final
retirement acknowledgment. The active-worker count includes the
unrelated connection, so this interval is not automatically the
held worker's individual retirement time.

Record a supported cause or an explicit unresolved hypothesis.

3. Repair the fixture's expected early-close handling

In channel_fixture.py, the expected closure branch omits
BrokenPipeError.

The existing test_eof_before_versions_then_reaccept reproduced
this failure on Linux/Python 3.12: the first leg terminated the
fixture and the replacement TLS connection was reset.

Handle the broken-pipe condition only in the lifecycle states where
early closure is already permitted. Preserve rejection of invalid
premature closure in other states.

Add:
- A deterministic injected-exception regression.
- The existing actual loopback early-close/reaccept control.
- The silent-first-socket reconnect control.
- Negative controls for absent or incorrect station-departure
  evidence where that witness is required.

Retain the distinction between the historical Windows failure and
this separately reproduced fixture defect.

For the future identity-negative hardware case, require evidence
that the correct station reached TLS, the fixture offered the Tor
certificates, and the board rejected the deliberately wrong
expected identity before sending NETINFO.

The old identity case failed before exercising certificate rejection.

4. Make the stress test diagnose responsiveness precisely

hardware_stress.rs currently combines connect, write, flush and read
inside one 450 ms timeout, then collapses all failures into zero.

Add bounded, sanitized phase outcomes and device-monotonic timing
for connection setup, request submission, reply completion,
timeout/error, native-wait entry/exit and retirement.

Add private peer timing for accept, station validation, request
receipt and echo send. Publish only allowlisted roles and durations.

Prepare a refined two-connection stress test:

- Establish and validate the unrelated connection before the
  measured stall/cancellation interval.
- Keep it open for a fresh, distinguishable echo exchange during
  that interval.
- Require the exchange to complete while the stressed owner is
  still charged and, for linger, before native close exits.
- Preserve the existing responsiveness bound and report connection
  setup latency separately.
- Retain the real exported cancellation/retirement ABI, ownership
  checks, denied readmission, heartbeat and failure-safe cleanup.
- Stay within two planned TCP admissions per stress case.
- Preserve the explicit test-only positive-linger policy.

Do not fix the historical failure merely by increasing the timeout.

Add focused controls for delayed admission, delayed reply, a reply
after the deadline, and premature owner release. Keep all ownership
and cleanup paths bounded.

5. Bind capture timestamps to the actual recording interval

capture_analysis.py retains packet duration but does not bind actual
packet timestamps to the receipt's recording interval.

The current synthetic positive control has packets at epoch 100+
and a receipt ending at 14, yet expects PASS.

Record and validate:
- Actual recorder start and completed stop.
- Readiness, board boot, terminal completion and observation tail.
- Finite first/last packet timestamps.
- Explicit timestamp precision/shutdown tolerance.
- Suitable monotonic timing for process lifetime and duration checks.

Account for packets captured before the readiness acknowledgement
and during recorder shutdown.

A quiet final tail is valid. Do not require a packet at the beginning
or end of every observation interval.

Add controls for:
- A shifted capture outside its recording interval.
- Invalid/nonfinite timestamps and reversed interval ordering.
- Valid packets before readiness but after recorder start.
- A valid quiet tail.
- Missing timing evidence, which must not become PASS.

6. Separate capture coverage from application success

Report distinct dimensions for:
- Recording and association coverage.
- Observed traffic-policy violations and admission accounting.
- Peer corroboration and application outcome.

A confidently attributed prohibited packet remains a finding even
if another coverage prerequisite is incomplete.

Absence of prohibited traffic requires qualified coverage before a
successful no-unexpected-egress result can be reported.

A fixture that fails to accept the second connection must not be
presented as proof that the recorder missed that connection.

Reanalyze the existing private captures using the revised validator.
Identify this as a new analysis with its own validator revision.
Preserve the original #059 verdicts and receipts. Do not retrofit a
new digest into an old receipt and call it contemporaneous evidence.

7. Targeted verification and publication quality

Run the focused tests needed for the changed code.

Reuse accepted historical tests and artifacts where their covered
implementation is unchanged. Do not repeat completed firmware builds
or broad suites solely for another report.

Rebuild affected stress profiles if their source changes. Bind the
new source, configuration, image and ELF identities before proposing
hardware execution. Keep canonical #055 evidence separate.

The original #059 Git blob contains an invalid UTF-8 byte in the
historical UniFi heading. Make an encoding-only correction, record
it, and preserve the original at its existing commit.

Keep credentials, addresses, station identities and raw packet
captures private. Apply the existing publication privacy checks.

8. Deliverables and next hardware proposal

Archive this assignment as:
docs/engineering/060-pr8-review-follow-up.md

Publish results as:
docs/engineering/061-pr8-review-results.md

Include:
- Confirmed findings and remaining hypotheses.
- Exact historical source recovery status.
- Fixture and validator regressions.
- Separately identified reanalysis of existing captures.
- Prepared stress artifacts and their identities.
- A concise proposed hardware matrix and connection budget.

Prepare, but do not execute, a targeted follow-up covering:
- Cold-clock capture binding: zero application admissions.
- Identity-negative certificate verification: one.
- Authenticated-loss reconnect: two.
- Refined held-worker test: two.
- Refined native-wait test: two.

That is a proposed seven-admission campaign, not an allocation.
Adjust the proposal only if the implementation demonstrates a
specific need, and explain it before any hardware execution.

Keep the completed #058 ledger unchanged.
Keep PR #8 unmerged.
Do not mark B/C/D or overall E complete from host-only fixes.

Return the new head commit, focused test results, supported failure
analysis and the concrete hardware proposal ready for review.