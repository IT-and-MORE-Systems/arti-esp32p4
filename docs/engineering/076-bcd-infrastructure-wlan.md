# Engineering Communication #076 — B, C and D over the infrastructure WLAN

Repository: IT-and-MORE-Systems/arti-esp32p4
Branch: feat/local-channel-validation, reviewed head 9efac40
Reference: #063, #074, #075, PR #8
Talk to Sascha in German. Repository material in English.

OBJECTIVE
Run the three open cases with their original images over the path that
passed in #074. Only the network path and the host runner change.

AUTHORIZATION
Sascha approved at most SIX new local TCP admissions on COM8 to the
controlled Windows peer: held 2, linger 2, channel-loss 2.
One attempt per case, no retries, no transfer between cases.
New separate #076 ledger. All older ledgers stay closed and unchanged.
No public relay, no COM14, no C6 firmware change, no eFuse or security
setting, no UniFi administration. Hotspot stays off.
Write only the factory application slot.

1. CORRECT #075 (documentation only, skip what is already done)
a) The confounder "Different day" looks wrong. #072 and #074 both ran on
   2026-12-08. Check the receipts and correct it.
b) Add a handshake comparison from review-064, 066, 072 and 074. Verify:
   all eight hotspot flows needed a repeated SYN-ACK, with the board ACK
   1,006 to 1,168 ms after the first SYN. #074 took about 6 ms with no
   retransmission.
c) For the four instrumented hotspot runs, list peer segments as seen or
   not seen at the SDIO hook. Up to the board FIN they appear to
   alternate. Report an observation, not a cause, and mark rows matched
   by timing only.
d) State that #053 recorded replacement-connection timeouts before any
   hotspot campaign, so D may have an independent cause.

2. RUNNER
Extend infra_campaign.py and reuse the existing fixture and validators.
Use these archived images, no rebuild. Verify app, ELF and embedded ID:
- held app    aba38b79fbc535d471b78e4fe1dfe2daab47c408ea61bd6b21a15212c45d6aad
- linger app  3b6eaddc171d58395d3a589dc5784ccacf31c426e2d6a8dffc4382aabc48b7f8
- channel app 7205513893f128789243d7b5bb11eb60978e54ac74305a3fec24dcb6a0e0af11
They predate the #070 Hosted RPC correction. Record this as a limit.
Keep all device deadlines and acceptance thresholds unchanged.
Reserve both admissions of a case atomically, directly before the
RAM-only provisioning frame.

channel-loss: the hotspot tether witness does not exist on this path.
Release the first leg on the device event station_loss_observed or a
real EOF. Report independent departure as UNAVAILABLE and describe the
changed release condition. Do not fabricate a replacement witness.

Add focused host controls for ledger limits, case order, a wrong image,
the stop rules and the new release condition. Commit before hardware.

3. RUN, IN THIS ORDER: held, linger, channel-loss
Use the #074 preflight, peer-side Ethernet capture and recovery.
After each case restore #049 and verify application, partition table,
all 262,144 Guard bytes and a boot with zero protected storage calls.

Stop rules:
- Recovery, identity or Guard check fails: stop everything.
- The preparation echo fails in held or linger: stop, keep the remaining
  admissions unspent and report. The path assumption is then wrong.
- A case fails after its preparation echo: record it, recover, continue.

4. REPORT #077
For each case: PASS, FAIL, INCONCLUSIVE or NOT_STIMULATED, device rc,
peer events, reserved / observed / accepted connections, packet timeline.
- held and linger: handshake time, preparation echo time, cancellation
  return, heartbeat gap, unrelated echo against the 450 ms bound,
  retirement time, remaining owners.
- channel-loss: both legs separately (TCP, TLS, VERSIONS, certificates,
  NETINFO), station loss, reassociation, first missing step if it fails.
Keep the historical B, C, D and E verdicts. These are new results.
Capture is peer-side only: no whole-device or no-leak claim.
If D fails, name the first unobserved step and propose one next test.
Do not run it.

Archive this assignment as docs/engineering/076. Commit by module with
conventional commits (type(scope): description). Run the privacy checks.
Pushing to feat/local-channel-validation is authorized. Update PR #8 and
keep it unmerged. Do not touch main.
Finish with a short German summary: result table, commit hashes,
admissions spent, COM8 recovery state.
