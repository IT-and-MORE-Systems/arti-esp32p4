SimpleGo Engineering Communication #070
From: Sascha / Project Owner
To: Codex / Native Tor Engineering
Subject: Correct Hosted RPC transaction lifetime before the power-save trial
Reference: #068, #069 and PR #8

OBJECTIVE

Resolve the two source-review findings in the pinned Hosted synchronous
RPC lifetime, then rebuild and verify both matched power-save profiles.

Preserve the accepted #069 controller behavior and historical artifacts.

This assignment allocates ZERO board admissions. Do not access COM8,
COM14, the hotspot or the installed C6. Keep PR #8 open and unmerged.

BASELINE

Repository:
IT-and-MORE-Systems/arti-esp32p4

Branch:
feat/local-channel-validation

Reviewed head:
1803849e102d19a8fd5c7f32793d9980b1b225a9

Archived #069 firmware source:
55c3fc5bb00d9a1d70fd51da8bee526ecc5cc912

Pinned ESP-Hosted source:
235aca95b52e3501b55eeb610b0275d288edc8c2

Continue in the existing dedicated worktree.
Archive this assignment and preserve unrelated work.

1. CONFIRM THE ACTUAL DEPENDENCY PATH

Bind the following findings to the exact Hosted sources and objects
used by the prepared P4 builds.

Record raw source identities and any existing local dependency patches.
Do not assume the published upstream source and prepared component are
identical without checking.

If the prepared component already contains a relevant correction,
document its actual ownership and locking behavior before changing it.

R1: REQUEST OWNERSHIP ACROSS RESPONSE TIMEOUT

Relevant upstream files:

host/features/eh_host_feat_rpc/src/eh_host_feat_rpc.c
host/features/eh_host_feat_rpc/src/eh_host_feat_rpc_tx.c

The synchronous request registers a waiter, enqueues the request and
waits for a response.

The TX queue stores the original app_req pointer. The worker later
reads its prefix and passes it to the serializer.

request_sync releases req after request returns, including timeout.

The reviewed path has no corresponding TX completion or cancellation
handshake that keeps the queued or actively serialized request alive.

R2: COMPLETION, TIMEOUT AND RESPONSE OWNERSHIP

Relevant upstream file:

host/features/eh_host_feat_rpc/src/eh_host_feat_rpc_uid.c

sync_post obtains the semaphore pointer under g_sync_mtx, then releases
that protection before storing the response and posting the semaphore.

sync_wait can concurrently remove the slot and destroy that semaphore.

The separate payload mutex does not protect semaphore lifetime.
Response ownership also needs to remain defined if completion and
timeout overlap.

These are source-review findings. Do not report them as reproduced
hardware failures or as the established cause of the earlier echo loss.

2. IMPLEMENT A NARROW, REVIEWABLE CORRECTION

Use a maintained upstream correction if one is directly applicable and
can be pinned and reviewed. Otherwise add a narrowly scoped, reproducible
patch through the existing isolated dependency preparation mechanism.

Do not modify the shared ESP-IDF installation or silently upgrade the
entire networking stack.

Establish explicit ownership for:

- A request before and after queue admission.
- A request being serialized.
- A caller whose response deadline has expired.
- A response arriving before, during or after timeout.
- The waiter and its synchronization object.
- Queued work during stop and cleanup.

Request storage must remain valid until no queue or serializer can use it.

Completion and timeout must arbitrate one terminal transaction outcome.
A response path must not use a synchronization object that can already
have been retired.

Every request and response must have a defined release owner.
Late responses must not wake a reused transaction slot or disappear
without an ownership decision.

Preserve bounded caller behavior and bounded resource use.

Do not replace the problem with:
- A longer timeout.
- Unbounded waiting for the TX worker.
- Permanent request retention.
- A pointer-validity check without lifetime protection.
- A semaphore-lock adjustment that leaves response ownership unresolved.

Preserve the public wrapper contracts used by Wi-Fi initialization,
get_ps, set_ps and ordinary teardown.

Review any shared asynchronous or fire-and-forget path actually affected
by the selected correction. Keep unrelated RPC behavior out of scope.

3. ADD FOCUSED LIFETIME REGRESSIONS

Exercise the actual affected RPC implementation through a controlled
host port or equivalent test seam. Do not test only a rewritten model
of the intended behavior.

Use deterministic scheduling and ownership accounting to check:

- Caller timeout while a request remains queued.
- Caller timeout while serialization still owns the request.
- Completion racing the timeout decision.
- A response arriving after transaction retirement.
- Queue rejection and serialization failure.
- Cleanup of retained work when processing resumes or stops.
- Reuse of transaction capacity after completed cleanup.

Check object lifetime before performing operations in the test seam.
The tests should detect an invalid ownership transition without relying
on an actual access to released memory.

Show that the relevant invariant checks detect the reviewed behavior
and pass with the correction.

Measure or assert the intended caller deadline independently of eventual
worker cleanup. Record retained-resource bounds and release counts.

4. PRESERVE AND REVERIFY THE POWER-SAVE CONTROLLER

Retain the matched workflow for both conditions:

get original
set requested
get configured
run at most one probe
set original
get restored

Keep the initial MIN_MODEM requirement and successful readback before TCP.

Preserve the separation between:
- Mode setup.
- Pre-close exchange result.
- Probe/worker result.
- Worker retirement.
- C6 mode restoration.
- Ordinary P4 recovery.

A matching readback after a failed restore setter must retain the
existing conservative restoration verdict.

Rerun the 30 controller scenarios and the five focused echo/observer
groups after integrating the dependency correction.

5. REBUILD THE MATCHED P4 PROFILES

Rebuild ps-min and ps-none from the same corrected dependency sources.

Retain the accepted sdkconfig, factory partition layout, C-only probe,
payload and timing requirements.

Run the linked audits and record:
- New application and ELF identities.
- Exact dependency patch and source identities.
- Linked corrected RPC paths.
- Common probe and receive-hook paths.
- Requested-mode selection.
- Image and relevant memory changes.
- The actual differences between the two profiles.

Do not assume the previous one-byte flash-text comparison still holds.
Measure the rebuilt pair and explain every relevant difference.

Preserve the #069 images and their original hashes.
Do not replace historical archives with rebuilt artifacts.

6. PREPARE THE FUTURE RUNNER INTERPRETATION

Record the required runner changes before the eventual hardware trial.

rx68_exchange_rc is the pre-close exchange result.
rx68_probe_rc and SG64 RX_RESULT include worker completion behavior.

For example, exchange_rc 0 with probe_rc 65 means that the exchange
completed while worker retirement remains unresolved.

The existing #066 single-result classification must not turn that
combination into a failed echo or full case acceptance.

Validate the ordered power-save telemetry separately from SG64:
- Correct requested enum for the matched profile.
- Initial mode and status.
- Setter and configured-mode readback.
- Whether the probe was actually attempted.
- Exchange and retirement.
- Restoration and any missing evidence.

A setup refusal means the probe was not attempted.
Missing or contradictory telemetry must remain explicit.

Keep the later factory-application-only installation plan. Do not
introduce the separately built bootloaders as another changed variable.

7. DELIVERABLE

Publish Engineering Communication #071 with:

- Actual prepared-source confirmation for R1 and R2.
- The ownership and synchronization correction.
- Focused regression results and caller/resource bounds.
- Reverified controller and echo tests.
- Rebuilt profile identities and linked audits.
- Remaining limitations.
- The updated proposal for two later hardware cases.

Confirm zero hardware access, zero radio changes and zero admissions.

Preserve all historical evidence and the closed #058, #062 and #066
ledgers. Update PR #8 without merging it.