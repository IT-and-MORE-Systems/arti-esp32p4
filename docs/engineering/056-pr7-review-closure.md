Engineering Communication #056
PR #7: correct the DMA sampling comparison and close the review

Continue in this existing Native Tor #052 chat, using the existing
dedicated worktree and feat/network-channel.

Model: GPT-6.2 Astra
Reasoning effort: Medium

Repository: IT-and-MORE-Systems/arti-esp32p4
Reviewed PR head: 185efacb7e9a558620c2b3e84885a91f36decc4e
Accepted main base: 26315eb8d677ff3046bd6af1d624dc8d70c429cd
PR: #7

Review disposition:

F1 is accepted within the documented source-review and host-evidence
scope. The exported caller receives logical completion before physical
retirement. Ownership, timeout retention and readmission gating were
reviewed across the Rust/C boundary.

The original F2 gaps are corrected. One narrow false-rejection issue
remains in the DMA measurement comparison.

1. Verify the starting state

Confirm the branch, worktree and PR head before editing.
Preserve existing work and inspect any intervening changes.

The authorization below covers the exact parser correction, its tests,
and closure documentation. If additional runtime changes or unrelated
integration changes are necessary, complete the independent work and
report that difference before merging.

2. Apply the minimal parser correction

File:
experiments/arti-p4-network/replay.py

Inside resources(), change:

    take("dma_largest", positive=True, high=free)

to:

    take("dma_largest", positive=True, high=internal_limit)

Add a short explanatory comment if useful.

Reason:
network.c obtains dma_free, dma_largest and dma_min through separate
API calls, with logging between them. A concurrent free can make the
later largest-block value exceed the earlier total-free measurement.
The independent capacity bound remains valid.

Keep these checks intact:
- Required fields, strict integer types and positive DMA measurements.
- The independent capacity limit.
- Valid lifetime-minimum checks.
- Phase ordering, failure counters and artifact identities.
- Ordinary phase heap bounds.

In particular, do not change the ordinary phase largest<=free check.
The ordinary phase emitter obtains those values from one
heap_caps_get_info result per memory tier.

3. Add a focused acceptance regression

Use an explicitly synthetic variation of a trace-enabled historical
case. At the final DMA measurement block, use:

    dma_free = 210000
    dma_largest = 220000
    dma_min = 208332

These values represent a possible free between the separate queries.

Demonstrate that:
- The reviewed validator rejects this otherwise valid measurement
  sequence because of the old cross-sample bound.
- The corrected validator accepts it.
- When based on the recorded channel-loss timeout case, the outcome
  remains reconnect-link-timeout. It must not become a successful
  authenticated reconnect.
- A largest-block value above the independent capacity still fails.
  Preserve the existing oversized-DMA control using 2**40.

Keep this synthetic regression distinct from original device evidence.
Do not modify historical UART files or their hashes.

4. Verify the bounded change

Run:
- The new acceptance regression.
- All existing 72 negative controls.
- The 13 original UART replays against their actual matched
  application and ELF archives.
- Relevant Python checks for the modified files.

Preserve all original outcomes, including the two reconnect-link
timeouts, the expected entropy-fatal stop and the five early failures.

The review environment already verified the one-line candidate using
synthetic artifact identities. Your original matched-artifact replays
provide the final local verification against the retained binaries.

No Rust rebuild, target rebuild, hardware run or public-relay attempt
is required solely for this parser/test/documentation correction.
Do not repeat unrelated completed tests.

5. Record the closure

Archive this assignment as:
docs/engineering/056-pr7-review-closure.md

Publish the results as:
docs/engineering/057-pr7-review-closure-results.md

Preserve report #053, report #055, their historical evidence, the
firmware sources and artifacts, and the complete security roadmap.

State explicitly that these remain open:
- Hardware execution of the corrected F1 source.
- Board-level cancellation behavior during an actual retirement stall.
- Authenticated COM8 reconnect.
- Independent whole-board traffic capture.

The twelve-attempt public campaign remains closed.

Describe the accepted integration as an experimental network-channel
milestone with those outstanding hardware gates. Do not mark the full
Tor client, transport READY state or production security release as
complete.

6. Conditional merge authorization

After the exact correction and required checks pass:
- Commit and push the focused change and closure documentation.
- Verify that the final PR diff contains only the intended follow-up.
- Check current GitHub mergeability and applicable required checks.
- Report absent checks accurately; do not describe them as passed.
- Merge PR #7 using a regular merge commit.

Do not squash, rebase or force-push. Preserve feat/network-channel
locally and on origin.

If main has changed from the accepted base, inspect that change.
Do not silently integrate unreviewed runtime changes or resolve a
substantive conflict under this narrow closure authorization.

7. Final handoff

Verify and report:
- Final PR head.
- Merge commit on origin/main.
- First and second merge parents.
- Equality of the merged tree and the final reviewed PR tree when
  merging against the unchanged accepted base.
- Focused regression and original replay results.
- Preservation of historical evidence.
- Worktree and branch synchronization.
- The remaining hardware and traffic-capture gates.

Prepare the closure report before merging. Put the resulting merge
SHA and parent verification in the final completion message; do not
attempt to embed a commit's own SHA into that same commit.