SimpleGo Engineering Communication #068
From: Sascha / Project Owner
To: Codex / Native Tor Engineering
Subject: Prepare a matched C6 power-save comparison
Reference: #065, #066, #067 and PR #8

OBJECTIVE

Prepare and verify a matched C-only comparison of:

A. WIFI_PS_MIN_MODEM
B. WIFI_PS_NONE

Use the existing one-byte receive probe and observation machinery.

This assignment covers implementation, host verification, target builds,
artifact audits and a concrete hardware proposal. It allocates ZERO
board connections and does not authorize device access or actual
radio-setting changes.

Keep PR #8 open and unmerged.

BASELINE

Repository:
IT-and-MORE-Systems/arti-esp32p4

Branch:
feat/local-channel-validation

Reviewed head:
b1633ae701f4f8c924f2429f3fcc6dd2fab6c485

Continue in the existing dedicated worktree.
Archive this assignment and preserve unrelated work.

All #058, #062 and #066 allocations remain closed. Preserve their
ledger hashes and historical evidence.

1. RECORD THE OBSERVABILITY FINDING

Document that no verified host-accessible interface currently supplies
the proposed tuple-matched C6 station receive observation after Wi-Fi
decryption and before Hosted forwarding.

Use the pinned sources to distinguish:

- The coprocessor-local default_wlan_sta_rx_callback.
- Optional global packet counters.
- Unsupported Hosted promiscuous and CSI receive APIs.
- The unidentified installed C6 firmware.

Do not treat protobuf declarations, global counters or a verbose
frame log as an implemented, complete per-flow observation channel.

Do not add or flash C6 firmware in this assignment.

2. IMPLEMENT A MATCHED C-ONLY COMPARISON

Prepare two profiles from the same source, differing only in the
requested power-save condition:

- WIFI_PS_MIN_MODEM
- WIFI_PS_NONE

Use the existing C probe, receive observer, one P, numeric endpoint,
connect bound and four-second combined send/reply deadline.

Preserve the same scheduling, socket behavior, SDIO configuration,
MTU, checksum settings, peer protocol and capture requirements.

Both conditions must execute the same power-save RPC workflow.
Do not add control traffic only to the NONE condition.

After association and before observer arming or TCP:

a. Read and retain the original mode.
b. Require the expected initial MIN_MODEM baseline.
c. Set the declared condition.
d. Read back and verify the requested condition.
e. Permit the existing probe only after successful verification.

After the measurement, restore the original mode and verify it by
readback before ordinary teardown.

Use the actual pinned eh_host_wifi_set_ps and eh_host_wifi_get_ps path.
Keep all RPC and cleanup operations bounded.

Record configured mode and RPC outcomes without exposing network
identifiers or credentials.

The installed firmware has demonstrated get_ps, but setter support
is not yet established on hardware. Handle that uncertainty explicitly.

3. FAILURE AND RESTORATION RULES

An unknown or unexpected initial mode prevents both setting the
test condition and starting TCP.

A failed setter or mismatched readback prevents TCP.

A failed setter may still have changed the coprocessor state.
If the original mode was known, attempt bounded restoration and
verify the result.

Do not assume that resetting the P4 or C6 restores the original mode.

Keep exchange outcome, retirement, power-save restoration and ordinary
board recovery as separate results.

Failed or unverified restoration must remain an explicit recovery gap.
It must not be hidden by a successful echo or an ordinary P4 boot.

Preserve native worker ownership and quarantine behavior. Do not tear
down networking as if a timed-out native worker had already retired.

No automatic application retries or fallback power-save modes.

4. CORRECT THE DEFERRED GENERATOR ISSUE

In rxdiag/prepare.py, preserve the original s_running condition around
both the inserted RX_SDIO_STAGING event and the existing log/counter
statement.

Check the generated fragment and rebuild both comparison profiles
from the corrected common source.

Do not modify the archived #065 sources, images, hashes or results.
Identify the new firmware revision separately.

5. FOCUSED VERIFICATION

Test the actual power-save control logic with a controlled RPC seam:

- Both successful conditions.
- Unknown or unexpected initial mode.
- Setter failure.
- Set success with incorrect or unavailable readback.
- An uncertain setter outcome that still requires restoration.
- Successful restoration.
- Failed or mismatched restoration.
- Probe error and unresolved retirement.

Verify that no TCP attempt is admitted before the requested condition
has been confirmed.

Verify that both conditions use the same successful control sequence
and preserve their original mode for cleanup.

Reuse the accepted echo and observer tests. Extend tests only where the
new behavior creates a concrete requirement.

Build and link both ESP32-P4 profiles.

Audit the matched ELF/application pairs for:

- The intended C-only probe.
- The intended requested mode.
- The actual set/get control path.
- The common receive hooks.
- The absence of unintended stress, Tor-link or retry paths.
- The accepted factory partition layout.

Record image sizes, relevant static resource changes, exact source
identities and artifact hashes.

Host tests and linked audits do not establish actual C6 setter behavior.
Keep that target-execution prerequisite explicit.

6. PREPARE THE FUTURE HARDWARE CAMPAIGN

Provide a concrete proposal for two fresh C-only cases:

- One MIN_MODEM control.
- One NONE condition.

Specify the same numeric endpoint and one-shot peer, one application
admission per case, fresh boots, readiness before provisioning and
independent capture before diagnostic reset.

Retain the existing station binding, full interval evidence, terminal
result, retirement coverage and five-second tail.

The proposal must include:

- Mode before setting.
- Setter result.
- Verified mode before the probe.
- Echo and SG64 outcomes.
- Host packet evidence.
- Original-mode restoration and verification.
- Ordinary #049 recovery and complete Guard verification.

No hardware campaign is allocated by this assignment. Do not initialize
a spendable new ledger or access COM8/COM14 during preparation.

7. INTERPRETATION

This comparison tests a power-save policy interaction. It does not add
a C6 receive observation.

A successful NONE sample would not, by itself, prove the exact cause
or establish a production fix.

Readback establishes configured policy, not continuous RF activity.
Preserve the documented coexistence limitation.

If both conditions fail, retain the unresolved host-to-P4 observation
gap. Do not infer a C6 drop merely from a missing P4 tuple event.

Preserve the historical B, C, D and scoped E verdicts.

8. DELIVERABLE

Publish Engineering Communication #069 containing:

- The C6 observation capability finding and pinned sources.
- The matched comparison implementation.
- Host verification and target audit results.
- Source and artifact identities.
- Failure and restoration behavior.
- The proposed two-case hardware plan.
- Explicit confirmation of zero hardware access and zero admissions.

Update PR #8 without merging it.

Preserve the original evidence, private network data, recovery artifacts
and all closed ledgers.
</pasted_content id="4ad7">
