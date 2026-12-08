Engineering Communication #072
From: Sascha / Project Owner
To: Claude Code / Native Tor Engineering
Subject: Reproducible preparation and matched Waveshare power-save comparison
Reference: #069, #070, #071 and PR #8

Continue in the existing dedicated worktree.

Repository:
IT-and-MORE-Systems/arti-esp32p4

Branch:
feat/local-channel-validation

Reviewed head:
c5b90b116ced33af085ad68bfacd02cf82ad931f

OBJECTIVE

Close the two small review findings below, then execute the prepared
MIN_MODEM versus NONE comparison on the Waveshare.

This assignment authorizes at most TWO NEW LOCAL TCP admissions:
one for ps-min and one for ps-none.

Use a separate #072 ledger. Do not modify or reopen the closed #058,
#062 or #066 ledgers. The public-relay campaign remains closed.

COM8 is the authorized Waveshare target.
COM14 belongs to the Messenger/Phone team and must remain untouched.

Communicate with Sascha in German. Keep code, documentation, commits,
PR text and engineering reports in English.

1. CLOSE THE REVIEW FINDINGS

A. Make the accepted board choice reproducible.

The #071 images explicitly selected ESP_HOSTED_P4_DEV_BOARD_FUNC_BOARD,
but the reviewed preparation scripts do not persist that selection for
a fresh lab.

Add the smallest appropriate reproducible preparation step.
Check the effective configuration after reconfiguration, including the
generated sdkconfig.h, against the accepted intended configuration.

Narrow or accurately document the packager's treatment of "# default:"
markers. It currently removes every such line, whereas #071 describes
five specific board-choice marker differences.

Verify the relevant configuration checks with a positive case and a
meaningful changed-configuration negative control.

Preserve the historical #069 and #071 artifacts.

B. Correct the slot-coverage description.

The existing loops perform 17 sequential transactions and reuse a freed
slot. They do not occupy all 16 synchronous slots simultaneously.

Correct the report and misleading test descriptions accordingly.
Do not expand this task merely to justify the stronger wording.

Reuse accepted results. Rerun verification affected by these changes.

2. PREPARE THE MATCHED EXPERIMENT

Use the corrected review-070 images recorded by #071, after checking the
local archive, application and ELF hashes against the published manifest.

If a firmware change is necessary, rebuild both profiles from the same
sources, rerun the affected linked audits, and publish fresh identities
before using them. Never overwrite historical artifacts.

The verified unchanged Rust archive may be reused for these C-only
profiles. Record that fact. Leave shared toolchain repair outside this
assignment.

Integrate the reviewed ps_telemetry interpretation into the actual runner.
Verify its bindings to the selected profile, expected ELF identity and
device terminal result before opening COM8.

Retain the existing numeric endpoint, one-shot P exchange and timing
bounds. No automatic application retries or extra diagnostic connections.

3. HARDWARE SCOPE AND PREFLIGHT

Use the established COM8 identity procedure and verify the Waveshare
ESP32-P4 identity and existing layout.

Verify the accepted recovery artifacts and privately preserve and check
the complete 262,144-byte Guard partition before the trial.

Install ONLY the factory application for each case, using the confirmed
existing partition table. Keep the existing bootloader and partition
table. Do not erase unrelated flash.

No C6 firmware changes, eFuse operations, Secure Boot or flash-encryption
changes. No access to COM14.

Use the existing private provisioning mechanism. Do not print or publish
credentials, station identities, private endpoint details or raw captures.

4. EXECUTE AT MOST TWO CASES

Run ps-min first. Proceed to ps-none only after the first case has
resolved worker ownership, verified restoration of the original C6 mode,
and completed ordinary recovery.

For each case:

- Arm the independent pre-ICS recorder and station witness before reset.
- Establish out-of-band peer readiness.
- Reserve one admission atomically before RAM-only provisioning.
- Verify the original MIN_MODEM condition.
- Set and read back the requested mode before permitting the probe.
- Perform at most one connection and one P exchange.
- Preserve the existing exchange and worker deadlines.
- Record original-mode restoration setter and readback separately.
- Retain the five-second observation tail.
- Verify ordinary #049 recovery, the application and partition identities,
  all Guard bytes, and the zero-protected-storage-call boot.

A refused setup or failed case does not create permission for a retry.
Account separately for reserved admissions and observed TCP openings.

Stop the case sequence if mode restoration, worker ownership or recovery
remains unresolved. Preserve the observed condition and report it.

5. KEEP THE VERDICTS SEPARATE

Report independently:

- image identity;
- mode setup and whether the probe was attempted;
- pre-close exchange result;
- worker completion and retirement;
- C6 mode restoration;
- capture coverage and observed traffic;
- ordinary recovery.

Exchange success with unresolved retirement is not full case acceptance.

A failed restore setter with a matching readback remains unverified.
A successful P4 recovery boot does not prove C6 mode restoration.

Missing or contradictory evidence remains an explicit gap.
Do not attribute the earlier receive failure to power saving unless the
actual comparison supports that conclusion.

6. DELIVERABLE

Publish Engineering Communication #073 with:

- the two review follow-ups;
- configuration and artifact identities;
- the per-case result matrix;
- reservation and observed-opening counts;
- matched UART and capture-analysis evidence;
- mode restoration and board recovery results;
- a precise conclusion and remaining limitations.

Restore the prior hotspot settings and remove temporary credentials.
Preserve all historical evidence.

Commit and push to the existing branch and update PR #8.
Leave the PR open and unmerged.

Proceed through the authorized preparation and two-case campaign without
asking again for routine permissions covered above. If a concrete
preflight requirement cannot be satisfied, complete independent work and
report the specific blocker without spending extra admissions.
