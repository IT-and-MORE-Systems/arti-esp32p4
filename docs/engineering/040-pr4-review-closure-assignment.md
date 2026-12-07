# SimpleGo Engineering Communication #040

From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Close the PR #4 review, preserve its measured scope, and merge

## Routing

| Setting | Instruction |
| --- | --- |
| Chat | **Continue the existing Codex chat for #038** |
| Model | **GPT-6.2 Astra** |
| Reasoning effort | **Medium** |
| Repository | `IT-and-MORE-Systems/arti-esp32p4` |
| Branch and worktree | Existing `feat/guard-commit-gate` worktree |
| Reviewed PR head | `8af4bc88ea30971c0d3fecfccaf85e4020f1f996` |
| Accepted base | `acd12f457f47af4312d04beba353f182f8d6be9f` |
| Result | Documentation closure, report #041, normal merge commit into `main` |
| Hardware | No device access is needed for this closure |
| Language | English in repository files and reports; German in conversation with Sascha |

## Review decision

PR #4 is accepted for the offline checkpoint and cancellation milestone defined in #038. No blocking correctness defect was independently confirmed in that scope. Apply the enclosed documentation patch, perform the limited closure checks below, and merge the reviewed implementation with a regular merge commit.

The review covered the actual GuardMgr capture and monitor path, the durable gate and its lifetime rules, worker ordering, NVS timing instrumentation, shared replay validation, original UART data, and preparation/build changes. The accepted source is exactly the reviewed head above.

## Evidence verified during review

Both original UART files match their published SHA-256 values. All 33 parsed records per boot equal the committed JSONL records. Independent arithmetic reproduced every published timing maximum. All 24 cancellation calls and all 24 waiter completions occurred before the corresponding NVS set exit.

| Measurement | Initializer | Ordinary boot |
| --- | ---: | ---: |
| Longest NVS set | 873,414 us | 882,918 us |
| Longest cancellation call | 4 us | 4 us |
| Longest call-to-waiter completion | 39 us | 39 us |
| Greatest requester lateness | 23,313 us | 17,407 us |
| Longest planned-due-to-waiter completion | 23,351 us | 17,442 us |
| Longest memory-only status query | 1 us | 1 us |
| Overlap misses | 0 of 12 | 0 of 12 |

The five new replay tests and ten preserved #037 synthetic validator tests passed during this review. Their fixtures were taken from the pinned repository. The Rust host race results and actual-ELF replay remain the published implementation evidence; this review did not rerun the Rust workspace, retrieve the binary target archive, perform a target build, or access hardware.

Source inspection supports the following conclusions:

- The real selected Guard and actual sample are captured before admission. The counted attempt consumes a ready identity-bound receipt after durable completion; the separate GuardUsable decision remains afterward.
- Local refusal and cancellation abandon the attempt rather than confirming or penalizing the relay.
- Request cancellation does not acquire the GuardMgr, namespace or control mutex. The status observer retains only two atomic flags and cannot keep the storage namespace alive.
- Worker completion can move a pending request to ready, but cannot revive a cancelled or failed request.
- One worker, capture-order checks, domain identity, revision checks under the namespace mutex, and rejection of raw `guards` stores prevent an old capture from replacing newer valid coverage.
- Late uncertain storage failure remains latched. Owner retirement and remount invalidate old permissions.

## Documentation patch

Use the enclosed `PR4-documentation.patch` from `SimpleGo-PR4-Review-Closure.zip`.

Patch size: **14,971 bytes**.

Patch SHA-256:

```text
71b82f45d148d5b7ab18975333694a8bc25b1de9f0bbda1a8ec3a295a103fe02
```

The patch changes only these three files:

- `docs/engineering/039-guard-commit-results.md`: repair encoding artifacts and record the precise remaining runtime integration boundaries.
- `experiments/arti-p4-gate/README.md`: make those boundaries visible from the experiment entry point.
- `HARDWARE.md`: use valid UTF-8, update the phone handoff to Sascha's reported availability and the intended Phone 17 continuation, and retain the separate COM8/COM14 scope.

The existing HARDWARE blob contains single-byte non-UTF-8 separator characters. Apply the patch as a file, without opening and resaving it in an editor. The original blob was reconstructed and verified against Git object `f750ee3953400eb2fd6d6c1c64b42296a97cca19`. The patch was applied with `git apply --check --index` followed by `git apply --index` in an isolated fixture using the exact three base blobs. Every resulting file matched the prepared UTF-8 bytes. `PATCH-VERIFICATION.json` records both blob identities and output hashes.

## Integration obligations retained for the next implementation

These are explicit limits of the accepted milestone, not evidence that the measured cancellation path failed:

1. The synchronous GuardMgr flush releases its mutex but then uses `futures::executor::block_on(done)`. It still blocks its caller. Periodic/final flush callers and other synchronous state operations must be adapted before they run on the sole Tokio worker.
2. The current gate has one current request. Every accepted successor, including maintenance, revokes the previous request even when active. Concurrent circuits need independently valid receipt/coverage lifetimes that survive ordinary maintenance while preserving retirement and storage-failure revocation.
3. Gate destruction joins the persistence worker. Prompt request cancellation and eventual worker cleanup remain separate. The measured 500 ms activation bound is not a bound for that join.
4. Real channels must consume revocation during both the usability wait and active I/O. The offline constructor and this experiment do not yet install this admission boundary in a live Arti channel/circuit path.

Keep these items in the next runtime/network integration scope. They do not require changing the tested implementation as part of this documentation closure.

## Execution

1. Confirm the active worktree and branch, a clean starting state, and the reviewed PR head. Refresh the remote PR/base information. If executable source has changed since the reviewed head, inspect and return that delta for review before merging it.
2. Check the patch hash, then run `git apply --check --index` and `git apply --index` with the extracted patch path. Review the staged diff. Routine line-ending handling may be resolved without altering source content or evidence.
3. Archive this assignment at `docs/engineering/040-pr4-review-closure-assignment.md`. Write the actual closure result at `docs/engineering/041-pr4-review-closure.md`, including the reviewed implementation head, patch identity, checks performed, and the unchanged hardware/network scope. Do not guess the future commit IDs.
4. Check that the added closure files and the three patched documentation files are the only changes from the reviewed head. Verify their links and UTF-8 decoding. Runtime source, preparation manifests, tests and original evidence must remain byte-identical to the reviewed revision. Reuse accepted tests and target artifacts; no new build, flash or UART replay is needed solely for these documentation changes.
5. Commit and push the documentation closure normally. Inspect any configured required checks for the final PR head. Merge PR #4 with a **regular merge commit** once those checks and the scope check succeed. Preserve the feature branch.
6. Fetch and verify the resulting `origin/main`, including that the final PR head is the merge commit's second parent and the accepted PR #3 base remains an ancestor. Report the final PR head, merge commit and worktree state to Sascha. Report any newer remote changes accurately rather than force-pushing over them.

The #041 file can refer to PR #4 and the reviewed implementation head. Supply the newly created final head and merge commit in the completion message; do not create a self-referential commit-ID requirement inside that same commit.

Keep COM8 on its installed ordinary image and leave COM14 outside this assignment. Keep the #033, #035, #037 and #039 evidence intact. This closure does not enable network providers.

## References

- [PR #4](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/4)
- [Reviewed report #039](https://github.com/IT-and-MORE-Systems/arti-esp32p4/blob/8af4bc88ea30971c0d3fecfccaf85e4020f1f996/docs/engineering/039-guard-commit-results.md)
- [Reviewed admission implementation](https://github.com/IT-and-MORE-Systems/arti-esp32p4/blob/8af4bc88ea30971c0d3fecfccaf85e4020f1f996/experiments/arti-p4-gate/files/crates/tor-persist/src/device/durable/gate.rs)
- [Reviewed GuardMgr integration](https://github.com/IT-and-MORE-Systems/arti-esp32p4/blob/8af4bc88ea30971c0d3fecfccaf85e4020f1f996/experiments/arti-p4-gate/files/crates/tor-guardmgr/src/checkpoint.rs)
- [Reviewed integration patch](https://github.com/IT-and-MORE-Systems/arti-esp32p4/blob/8af4bc88ea30971c0d3fecfccaf85e4020f1f996/experiments/arti-p4-gate/gate.patch)
