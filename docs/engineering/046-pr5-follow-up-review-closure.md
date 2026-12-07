# SimpleGo Engineering Communication #046

From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: PR #5 follow-up accepted; documentation closure and regular merge

## Routing

| Setting | Instruction |
| --- | --- |
| Chat | Continue the existing Codex chat for #042 and #044 |
| Model | GPT-6.2 Astra |
| Reasoning effort | Medium |
| Repository | IT-and-MORE-Systems/arti-esp32p4 |
| Branch/worktree | Existing feat/client-state-runtime worktree |
| Accepted implementation head | `3d85c2709ce0ddc4134539c710ebbe545a813762` |
| Reviewed main base | `2b8042ccaa097bfc343b566c94b8bb7b2dc144ca` |
| Result | Documentation closure, regular merge of PR #5, report #047 |
| Hardware | No device access is needed for this closure |
| Language | English in the repository; German in conversation with Sascha |

## Review decision

Both findings from #044 are resolved. No blocking finding remains in this focused follow-up. PR #5 is accepted for a regular merge on the reviewed base, with only the documentation closure described below added afterward.

The accepted scope is the offline client lifecycle, independent local operations, maintenance and durable state. Live Tor networking and the integrated messenger resource budget remain future milestones.

## R1: Due maintenance receives the next dispatch

The fused timer now precedes the command receiver in the actual select_biased! loop. After already-started work and its accepted storage dependencies finish, an expired timer runs before another ordinary trigger. Both periodic component captures complete before the next interval starts.

The two regressions drive the real actor and verified storage path in both directions. They make the timer ready while a commit is held, queue same-key work, and inspect the other component through an independent state manager before the next ordinary capture. The reviewed-behavior patch restores precisely the earlier request-first dispatch.

This establishes dispatch fairness. Physical storage latency still determines when the current work can finish.

## R2: The monitor FIFO orders final Guard capture

The final-snapshot marker uses the same queue as ordinary monitor outcomes. The daemon applies messages preceding the marker, captures the bounded Guard state, returns it and retires its receiver. Marker insertion is the cutoff, after previously accepted storage jobs drain. Later reports cannot change the final snapshot.

The Guard mutex is released before awaiting the reply. The independent physical writer waits for the asynchronous consumer while the components and runtime remain retained. Final persistence, writer join and namespace cleanup precede Closed. Caller-held Selection or Usability values and a discarded drain receiver do not prevent cleanup.

The two real-path regressions cover a success queued before the marker and a successful attempt whose monitor publication is delayed until after the marker. They inspect persisted confirmations after reopening and reject premature Closed. The substituted old behavior restores the original direct snapshot.

## Independently checked evidence

Source review covered both corrections, their tests, the old-behavior substitution and unchanged coordinator ownership/drain ordering.

The published text evidence was fetched at the accepted implementation head and checked against its Git blob identities. Independent review:

- Recreated all 35 new UART records and the committed row-verdict output byte-for-byte.
- Confirmed all twelve cancellation calls, waiter completions and all five post-cancel sibling completions occurred before the corresponding NVS set exit. This every-trial check is stronger than the validator's per-key coverage requirement.
- Ran the seven new evidence mutation controls; every mutation was rejected.
- Recreated both historical #043 record/verdict pairs and reran the seven historical ordinary mutation controls.
- Verified all eight overlay entries, the overlay manifest, six tool hashes, the reviewed-behavior substitution and the archived assignment against their recorded SHA-256 values.
- Confirmed the compare contains no change to the original #043 report or evidence directory.

| Verified UART measurement | Result |
| --- | --- |
| Trials | 12 |
| Planned cancellation due time to waiter completion, maximum | 18,919 us |
| Actual cancellation call to waiter completion, maximum | 14 us |
| Heartbeat gap, maximum | 46,216 us |
| NVS set duration, maximum | 866,799 us |
| Measured sibling deliveries | 175 |
| Final drain | 31,567 us |
| Last observed Guard fixture revision | 42 |
| Phase 31 free internal heap | 338,380 bytes |
| Phase 31 free PSRAM | 29,243,144 bytes |

The phase 31 changes from #043 are 28 fewer free internal bytes and 4,096 fewer free PSRAM bytes. The reported application sizes yield the stated increase of 4,160 bytes, to 2,757,504 bytes.

Review did not rerun Rust tests, retrieve binary archives, perform an actual-ELF replay, rebuild a target or access hardware. The 21 passing Rust tests, four expected old-behavior failures and archived actual-ELF replay remain Codex's published execution evidence. The UART's ELF identity agrees with the manifest; this does not independently verify the ELF bytes.

The repository copy of #044 is a plain-text rendition whose actual bytes match inputs.json. Its substantive requirements are retained. The review does not assert byte identity with the original Markdown handoff.

## Preserve these identities

| Item | SHA-256 |
| --- | --- |
| Session overlay manifest | `aa6883c3ce60d55c6bd49c2e6322df0af572b4ab4b7efb3b3c0615930cac3aa4` |
| New UART, 17,569 bytes | `f755e2b9048d825e80b6cc62030f37ca2c999bae499b0a873a6562b660733262` |
| Published ordinary application | `ec5e2d40048357d567c6e5887bbbe83cf2ab3e785042bd4797e89260498b2140` |
| Published matched ELF | `fa92ca1c7b04e8190c163a45e966e04660a98ce5388b885966b054ab378fa96d` |
| Published target archive | `3979faaef0161fe94a41690b9f73e6d48f363c286ab0f23749b2ef8335b4314f` |

The accepted source is one commit ahead of the previous review head ca56ae076056ba5b00cddd8909b4b7aa0790331e. At review time GitHub reports PR #5 open, mergeable and unmerged, with main still at the reviewed base. No commit statuses or check runs are attached to the accepted head. Recheck the applicable merge requirements at the final documentation head.

## Closure work

1. Confirm the existing worktree, branch and remote head. Inspect any advance beyond the accepted implementation head before proceeding. Preserve the accepted implementation and its source/evidence identities.
2. Archive this assignment, preserving its Markdown, at docs/engineering/046-pr5-follow-up-review-closure.md. Add docs/engineering/047-pr5-review-closure-results.md recording the review disposition, exact accepted implementation, verification scope, unchanged target evidence and closure checks. Update the PR #5 status sentence in docs/ROADMAP.md to record accepted review and link the closure report. Keep trusted entropy/time and live networking as outstanding work.
3. Limit this closure commit to those three documentation files. Validate UTF-8, relative links and the diff. Confirm the runtime sources, patch, overlay/input manifests, #043/#045 reports and their evidence are byte-identical to the accepted head. Reuse the accepted builds and hardware measurements; this documentation-only closure needs no Rust build, new replay or board run.
4. Commit and push normally to the existing branch. Check the final PR head, base and applicable checks again. Merge PR #5 using a regular merge commit with the final head as the expected-head condition. Preserve the feature branch and tested commit ancestry. If the base or implementation has changed materially, assess that change before applying this review acceptance; do not force the reviewed result onto a different tree.
5. Fetch and verify the resulting merge: its first parent must be the reviewed main base and its second parent the final PR head for this unchanged-base closure. Verify that origin/main points to the reported merge and contains the accepted implementation. Leave the feature worktree clean and synchronized with its own remote branch.
6. Return report #047, the final documentation/PR-head SHA, the merge SHA and parent verification, the actual check status, and the clean-worktree result. Record final Git identities in the handoff reply without rewriting the report solely to embed its own commit hash.
COM8 remains at the accepted #045 ordinary image and the last measured fixture revision 42. A reset would execute another workload, so this closure must not open either device port. COM14, C6 firmware, SD, eFuses, Secure Boot and encryption settings are outside this documentation task.

## References

- [PR #5](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/5)
- [Accepted report #045](045-pr5-runtime-review-results.md)
- [Reviewed client actor](../../experiments/arti-p4-session/files/crates/arti-client/src/session.rs)
- [Reviewed Guard adapter](../../experiments/arti-p4-session/files/crates/tor-guardmgr/src/session.rs)
- [Four regression cases](../../experiments/arti-p4-session/files/p4-runtime-probe/tests/review.rs)
- [Matched evidence directory](../../experiments/arti-p4-session/evidence-045/)
