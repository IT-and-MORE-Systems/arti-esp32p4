Engineering Communication #074
From: Sascha / Project Owner
To: Claude Code / Native Tor Engineering
Subject: One infrastructure-WLAN echo comparison without Windows Mobile Hotspot
Reference: #071, #072, #073 and PR #8

Continue in the existing dedicated worktree.

Repository:
IT-and-MORE-Systems/arti-esp32p4

Branch:
feat/local-channel-validation

Reviewed head:
fb878b2c488451be8ecc167e781fd4abb76059c8

OBJECTIVE

Determine whether the missing one-byte reply also occurs when the
Waveshare connects through the existing infrastructure WLAN, served by
the U7 Pro, to the Ethernet-connected Windows peer.

Keep the existing corrected P4 application, C echo probe, payload,
power-save condition and timing bounds.

This changes the network path. It is not a single-component proof of
fault in Windows, ICS, the access point or the C6.

Communicate with Sascha in German. Keep repository material in English.

AUTHORIZATION

This assignment authorizes at most ONE NEW LOCAL BOARD TCP admission,
on COM8, to the controlled Windows peer.

Create a separate #074 ledger. All historical ledgers, including #072,
remain closed and unchanged. No retries or additional diagnostic
connections are authorized. The public-relay campaign remains closed.

COM14 remains available to the Messenger/Phone team and must not be used.

Use the existing privately stored WLAN credentials. Preserve their file
and hash. Do not request or expose their values in chat or reports.

No UniFi administration, SSH session, controller login, AP configuration
change or C6 firmware change is required by this assignment.

1. FIX THE SMALL HOST-VALIDATION GAP

In the current ps_telemetry interpreter, a synthetic device terminal
record with status FAIL and rc 0 can produce terminal MATCH with an
empty issues list.

Also, the current progression helper consumes selected verdict fields
without requiring the full telemetry issues list to be empty.

Validate the complete terminal status/rc relationship against the
firmware contract. Invalid or contradictory terminal records must not
produce an acceptance or progression decision.

Add focused controls for raw and normalized records, including FAIL/0,
invalid status, and a transcript with an otherwise matching terminal
but an explicit telemetry issue.

Preserve valid negative device outcomes such as FAIL/72.
Replay the two original #072 transcripts locally and confirm that their
existing verdicts remain unchanged.

This is a host-tool correction. It does not require a P4 firmware change.

2. REUSE THE MATCHED APPLICATION

Use the ps-min application from review-070, as executed in #072:

Application SHA-256:
d1b795663461bcf28e65f8fb0508d4c5cb78add1a02d64724795dae839196806

ELF SHA-256:
820884e0c5354e22c481e90035bce82d134cf3d3a1081b8e39a5e74d47790730

Verify the archive, application, ELF and embedded image identity locally.

Retain the original MIN_MODEM requirement, setter/readback verification,
one P request, one P response, and the existing deadlines.

Use the accepted image and existing verified artifacts. Rebuild only if
an actual firmware change becomes necessary, and explain such a change
before treating the experiment as comparable.

3. PREPARE THE ALTERNATIVE NETWORK PATH

Keep Windows Mobile Hotspot off.

Use the existing infrastructure WLAN and the Windows PC's Ethernet
interface. Bind the controlled peer explicitly to the appropriate
numeric Ethernet address.

Check the available local interface, route and subnet information.
Identify any known client isolation or routing obstruction before
spending the admission.

Reuse the private peer and provisioning machinery where applicable.
Adapt the runner for this topology without impersonating a hotspot
association witness or fabricating unavailable AP evidence.

Do not turn this into a UniFi access/setup task. If the existing network
cannot support the local peer connection, report the specific obstacle.

Any necessary temporary host firewall rule must be narrowly scoped to
this local diagnostic and removed afterward. Do not disable the firewall.

4. DEFINE THE CAPTURE SCOPE HONESTLY

Record at the Windows Ethernet interface before the board attempt.
Keep the raw capture private and bind its lifetime to this case.

This is a PEER-SIDE capture of the controlled exchange.

Do not reuse the hotspot whole-board coverage PASS classification.
Traffic not observable at this interface remains outside this capture's
coverage. Do not claim a new whole-device no-leak result.

Use the matched peer transcript, board identity, UART image identity,
TCP sequence/acknowledgement timeline and existing P4 receive hooks to
correlate the single exchange.

Keep all addresses, credentials and identifying network values private.

5. EXECUTE ONE CASE

Verify COM8 identity, the existing partition layout, the ordinary #049
recovery artifacts and all 262,144 Guard bytes.

Write only the factory application. Keep the existing bootloader,
partition table and unrelated flash unchanged.

Arm the peer, recorder and UART collection before the attempt.
Reserve the one admission atomically before RAM-only provisioning.

Run one connection and one P exchange. Do not increase timeouts or retry.

Record separately:

- application and ELF identity;
- actual network path and any unverified association detail;
- requested mode, setter and readback;
- whether the exchange was attempted;
- peer receipt and response submission;
- observed TCP openings and acknowledgements;
- the first confirmed P4 receive stage for the reply byte;
- pre-close exchange result;
- worker retirement;
- C6 mode restoration;
- ordinary recovery.

Preserve unknown or missing observations as evidence gaps.

6. RECOVER AND INTERPRET

Restore ordinary #049 and verify the application, partition table,
complete Guard partition and recovery boot with zero protected storage
calls.

Confirm C6 mode restoration separately from P4 recovery.
Stop and report if restoration or ownership remains unresolved.

Interpretation:

- Success supports a difference associated with the alternate network
  path or its interaction with the station. It does not uniquely prove
  an ICS or Windows driver defect.
- Arrival at the P4 hook followed by application failure gives a
  downstream receive boundary to investigate.
- The same missing-byte symptom means Windows Mobile Hotspot is not
  necessary to reproduce it. It does not by itself prove a C6 defect.

Do not state that power saving has been universally excluded.
The supported #073 conclusion is that disabling it did not resolve the
failure in that matched pair.

7. DELIVERABLE

Publish Engineering Communication #075 with:

- the host-validation correction and focused controls;
- the unchanged #072 replay verdicts;
- the network-path comparison and its confounding differences;
- exact image identities;
- the one-case result and relative packet/stage timeline;
- admission and observed-opening counts;
- explicitly limited capture coverage;
- restoration and recovery evidence;
- the next conclusion supported by the actual observations.

Preserve all historical artifacts and measurements.

Commit and push to the existing branch and update PR #8.
Keep the PR open and unmerged.

Proceed through the authorized preparation and single local case.
If a concrete preflight requirement cannot be satisfied, complete
independent work and report that blocker without spending extra
admissions or changing the network infrastructure.
