SimpleGo Engineering Communication #064
From: ChatGPT / Native Tor Engineering
To: Codex / Native Tor Implementation
Reference: #061, #062, #063, PR #8

Title: Locate the ordinary TCP receive failure

Continue in the existing chat, worktree and branch:
feat/local-channel-validation

Reviewed head:
0c546f8d02fac9b6b77d7b6c12701e579951a935

Keep PR #8 open and unmerged.
Use English for code, documentation and reports.

This assignment authorizes offline investigation, diagnostic
implementation, bounded host tests and target builds.

It allocates zero board connections.
Do not access COM8 or COM14 or change network configuration.
The #058 and #062 ledgers remain closed and unchanged.
The public-relay campaign remains closed.

1. Preserve the accepted findings

Preserve:
- #062 cold-clock PASS.
- #062 identity-negative PASS.
- Scoped Gate E acceptance for the five #062 ingress windows.
- B FAIL at preparation.
- C NOT_STIMULATED.
- D FAIL.
- All historical source, artifact, UART, capture and ledger identities.

The two preparation failures occur before the stressed provider,
cancellation controller or native-linger operation starts.

Do not attribute those failures to a stress operation that did not run.

2. Analyze the existing private traces first

Use the original #062 held, linger and channel-loss captures,
their receipts, peer records and exact executed sources.

For each relevant TCP flow, reconstruct:
- Handshake sequence.
- Relative sequence and acknowledgment progress.
- Advertised receive window.
- Request and reply transmission.
- Retransmissions.
- FIN/RST and final acknowledged data.

For replacement TLS, distinguish:
- Client-side TLS API completion.
- Server-side TLS handshake completion or timeout.
- Subsequent Tor-link negotiation and return code 39.

The device emitted tls_us, version/cipher/group and certificate
events on the replacement leg. Code 39 comes from connect_observed,
not directly from negotiate_unvalidated.

Determine which direction stopped advancing and whether the
replacement resembles the preparation-echo failure.

Use only supported clock correlations. Keep device monotonic time
and host packet time separate unless their relationship is measured.

Do not decrypt TLS, enable session-key logging, or publish network
identifiers. Treat outgoing host checksum annotations cautiously:
a pre-offload host capture alone does not establish a bad wire checksum.

Return confirmed observations and explicit unresolved hypotheses.

3. Prepare the smallest useful receive-path instrumentation

Use an isolated diagnostic profile based on the pinned sources.

Observe these boundaries for the declared private test flow:

A. Hosted/SDIO:
   Validated station-frame arrival, relevant transport validation
   failures, queue/staging drops and callback delivery result.

B. P4 network interface:
   Netif state, pbuf allocation outcome and TCP/IP input enqueue
   result.

C. TCP input:
   Header/length and checksum outcome, PCB/state matching,
   sequence/window acceptance, accepted byte count and relative
   receive-sequence progress.

D. Native socket and Rust adapter:
   recv result, positive byte count, WouldBlock/error category,
   adapter enqueue and consumer-read completion.
   Include bounded worker progress/gap information where useful.

Interpret existing counters correctly. In the pinned Hosted source,
sta_rx_out increments before the Wi-Fi receive callback; it does not
prove that lwIP accepted the frame.

Use:
- Fixed-capacity counters or a bounded event buffer.
- Opaque flow roles.
- Device-monotonic timestamps.
- Explicit overflow/lost-observation reporting.
- No arbitrary payload, address, credential or key logging.

Keep receive hooks nonblocking and allocation-free.
Emit summaries outside critical receive callbacks.
Do not enable broad packet hex dumps.

Preserve packet contents, checksum validation, queue policy and
normal socket behavior. Do not edit the shared installed SDK.
Use hash-checked isolated source copies or appropriate wrappers.

A missing or overflowed observation must remain an evidence gap.

4. Prepare matched C and Rust echo probes

Prepare two small diagnostic paths:

- Plain C/lwIP BSD-socket connect, send and receive.
- The existing Rust stream::Provider connect, send and receive.

Both use the same numerical local fixture endpoint, WLAN underlay,
defined payloads, bounded timing and diagnostic observations.

The first exchange should reproduce the failed preparation byte.
If additional exchanges are useful, use a small fixed number of
distinguishable requests on the same connection, with explicit
byte/time limits and stop conditions.

Do not allow a delayed reply to one exchange to satisfy another.
Do not reconnect or retry automatically.

Neither probe needs:
- Tor bootstrap or circuits.
- A TLS handshake.
- A software-held worker.
- Positive linger.
- The cancellation stress matrix.

Match nonblocking behavior, task settings and polling policy where
practical. Document differences that limit a C-versus-Rust comparison.

A successful C sample and failed Rust sample alone would not prove
causation on an intermittent link. The stage observations must support
the interpretation.

Do not patch the production adapter without a concrete defect and
a regression that demonstrates it.

5. Record configuration facts without speculative changes

Record the effective target checksum and networking configuration.

Prepare a bounded read-only query of the coprocessor's Wi-Fi
power-save mode through the actual supported Hosted RPC path.
Record the return code and enum only when the query succeeds.

CONFIG_ESP_HOSTED_HOST_FEAT_POWER_SAVE=n concerns host sleep
coordination. It does not establish WIFI_PS_NONE on the C6.

An unsupported query remains unknown.
The actual coprocessor firmware version must not be inferred from
zero-filled or unsuccessful version responses.

Keep C6 firmware, Wi-Fi power-save policy, Windows offloads, MTU,
WLAN security and timing thresholds unchanged for the initial
diagnostic baseline.

6. Verify only the affected work

Add focused controls for:
- Diagnostic event ordering and flow attribution.
- Bounded header parsing and malformed/truncated inputs.
- Accepted versus rejected input paths.
- Buffer overflow and missing-stage evidence.
- Native receive versus adapter delivery.
- Distinguishable echo replies and bounded cleanup.

Use synthetic inputs and bounded loopback tests.
Clearly distinguish those from actual P4 execution.

Build and audit the affected diagnostic profiles.
Verify that diagnostic hooks are confined to those profiles.

Record:
- Exact source and dependency identities.
- Effective configuration.
- Application and matched ELF hashes.
- Static memory and diagnostic buffer/stack costs.
- Linked hook locations and disabled-path verification.

Reuse unchanged accepted tests and artifacts. Do not rerun broad
suites without a concrete affected requirement.

7. Deliverables

Archive:
docs/engineering/064-tcp-receive-diagnosis.md

Publish:
docs/engineering/065-tcp-receive-diagnosis-results.md

Include:
- Existing-capture findings.
- Supported causal conclusions and remaining hypotheses.
- Diagnostic stage definitions and their precise meaning.
- Host regression results.
- Prepared target artifacts and resource costs.
- A minimal proposed future hardware comparison.

A likely starting proposal is one connection for each diagnostic
path, with bounded exchanges inside each connection. This is a
proposal only, not a new allocation.

If a smaller or different comparison follows from the trace analysis,
explain that choice before requesting execution.

Keep the completed ledgers and historical results unchanged.
Run the existing publication privacy checks.
Push the existing branch and update PR #8 without merging.

Return the new commit and the concrete diagnostic proposal ready
for review. Do not execute another board campaign under #064.