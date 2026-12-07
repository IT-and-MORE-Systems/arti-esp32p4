SimpleGo Engineering Communication #044
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Resolve PR #5 maintenance fairness and final Guard-state ordering
Routing
Setting	Instruction
Chat	Continue the existing Codex chat for #042
Model	GPT-6.2 Astra
Reasoning effort	High
Repository	IT-and-MORE-Systems/arti-esp32p4
Branch/worktree	Existing feat/client-state-runtime worktree
Reviewed head	ca56ae076056ba5b00cddd8909b4b7aa0790331e
Accepted main base	2b8042ccaa097bfc343b566c94b8bb7b2dc144ca
Result	Focused fixes, regression tests, updated target evidence, report #045, updated PR #5
Review status	Changes required; keep PR #5 open for the follow-up review
Hardware	Existing Waveshare COM8 laboratory authorization; COM14 remains outside scope
Language	English in source, documentation and reports; German in conversation with Sascha


The implementation substantially meets #042. Independent review confirmed the published target measurements and found no additional blocking defect in per-key write ordering, receipt withdrawal, shared checkpoint dependencies or namespace ownership through the writer join. Resolve the two current-runtime issues below before merging. Do not expand this task into live networking or an unrelated redesign.
Review evidence already established
Both original UART files were checked against their Git blobs and published identities. Each contains 35 records matching its committed JSONL. Row validation and independent arithmetic reproduced the published verdicts and maxima. All 24 cancellation calls and waiter completions preceded their corresponding NVS set exit. All five siblings delivered after cancellation and before set exit in every original trial; each boot contained 180 successful sibling deliveries. The seven published replay mutation controls passed during review.
Measurement	Migration	Ordinary
Longest NVS set	873,307 us	885,810 us
Longest call-to-waiter completion	14 us	15 us
Longest planned-due-to-waiter completion	18,226 us	19,581 us
Longest heartbeat gap	43,659 us	45,779 us
Overlap misses	0 of 12	0 of 12


Review did not rerun the Rust workspace or retrieve the binary ELF archives. The 17 Rust tests and actual-ELF replays remain the implementation's published evidence. The two findings below are source-based concurrency findings, not claims that the original board runs failed.
R1, P2: An expired periodic timer can starve behind ready commands
Source: experiments/arti-p4-session/files/crates/arti-client/src/session.rs, lines 60-65 and 77-85 at the reviewed head.

The futures::select_biased! loop checks recv.next() before the expired timer. A producer can keep the bounded command queue ready while each physical write completes. The queue bounds simultaneous commands, but it does not bound how many commands can be chosen before the timer. Consequently, continuous Guard-only triggers can postpone periodic timeout persistence indefinitely. Continuous timeout triggers can likewise postpone ordinary Guard maintenance.

The autonomous 60-second test has no ready-trigger competition, so it does not cover this case.
Required correction
Make an already-due maintenance tick eligible before another ordinary trigger. Moving the fused timer branch ahead of recv.next() is a small possible correction; an explicit due-time check is also acceptable. Preserve the existing timer reset after the periodic work and clean termination when the session closes. Document the maximum scheduling deferral in terms of already-started work rather than claiming that a blocked medium must finish by the interval deadline.
Regression evidence
Exercise the actual actor dispatch and capture path with both a ready command and a due timer. Keep supplying one key's bounded triggers while the other key is dirty. Show that the other key reaches verified durable storage within a defined finite number of dispatches once the current write can finish. Test both directions, and confirm ordinary trigger completions and shutdown still work.

The regression must fail against the reviewed request-first implementation and pass with the correction. A test-controlled timer/interval is acceptable if it drives the same dispatch code and leaves the target's normal interval unchanged. Do not substitute a separate toy scheduler or rely on probabilistic task timing.
R2, P2: Final capture is not ordered after already-queued monitor outcomes
Sources at the reviewed head:
- files/crates/tor-guardmgr/src/session.rs, lines 21-36: Selection::connect reports monitor.succeeded() and returns the separate Usability object.
- The same file, lines 94-96: session_final() locks and serializes the current Guard sets without a status-queue fence.
- files/crates/tor-persist/src/device/durable/session.rs, lines 318-320 and 339-347: the writer performs final capture and cleanup publishes Closed.
These are relative to experiments/arti-p4-session/.

A success report can already be queued when close starts, while the real Guard status daemon has not processed it. The independent physical worker can then capture and persist the pre-success Guard state and complete shutdown. Processing the success later changes only the in-memory state, after the final flush. This does not invalidate the earlier durable sampled-Guard checkpoint, but it can lose a completed connection's confirmation during an orderly shutdown.

This interleaving does not require an immediately-ready GuardUsable: public Selection::connect already returns after queuing success and before awaiting usability.
Required correction and precise contract
Define the final-flush cutoff. At minimum, monitor outcomes enqueued before that cutoff must be applied before the final Guard snapshot. Add an asynchronous status-queue barrier or an equivalent ordered retirement protocol. Define how reports arriving after the cutoff are handled, including an attempt whose completion and monitor publication race with close.

Keep prompt close/revocation separate from eventual drain. Do not hold the GuardMgr mutex while waiting for the status daemon, make the sole Tokio worker synchronously wait for a queue fence, or introduce a persistence-worker self-wait. Retain the component/runtime ownership needed for the barrier and final write. Dropping the drain waiter must remain safe.

Do not wait indefinitely for arbitrary caller-held Selection or Usability objects to be dropped. Order accepted status events through the defined cutoff and apply a clear retirement policy afterward. Preserve exactly one monitor outcome per attempt; avoid fabricating relay failures or duplicate success reports.
Deterministic regression
Pause processing in the real status daemon through a test hook without holding the GuardMgr mutex or stopping the entire runtime. Select through the actual client session and complete Selection::connect(async { Ok(()) }) while the success message remains queued. Start close and establish the final-capture ordering. Release the daemon, finish drain, then reopen the durable state and check that the Guard confirmation is retained.

The reviewed implementation should demonstrate the missing ordering in this controlled case. The corrected implementation must keep immediate revocation responsive and must not publish Closed before the required event application and final write. Also cover dropping the drain waiter and a success/close boundary race without double monitor reporting.

If the exact pinned implementation provides an existing ordering guarantee that invalidates this interleaving, demonstrate it with the real-path regression and a precise trace instead of adding an unnecessary second mechanism. Source inspection in this review found no such fence.
Preserve the accepted behavior
Keep the eight independent operation slots, checked generations, bounded queues and payloads, latest-envelope staging, managed-key write exclusion, and global revocation on uncertainty. Retain owner capability through physical completion and join. The fixes must preserve the absence of collateral cancellation during healthy maintenance.

Keep actual network providers disabled. Hosted and client-managed CircMgr paths remain distinguishable; do not broaden the claim from local operations to Tor circuits, real socket shutdown or SMP isolation.

The ordinary image is currently 2,753,344 bytes. Relative to #039, phase 31 had 37,640 fewer free internal bytes and 278,532 fewer free PSRAM bytes. Report the new image and resource delta after these fixes. This standalone result does not establish the original 40 KiB additional-internal-RAM target in the messenger. No stack-size reduction or unrelated memory optimization is requested in this correction.

Clarify memory accounting if updating the report: final capture can allocate an additional bounded 16 KiB serialized object outside the four runtime capture permits. Envelope staging/readback and temporary parsed metadata are also separate from that payload counter.
Validation and hardware scope
1. Confirm the current PR head and worktree. Preserve #043 as the original measured baseline and retain its archives and raw files unchanged.
2. Add the focused real-path regressions. Run them against the reviewed behavior to establish the failures or resolve the stated ordering question, then against the fixes. Retain the relevant existing session, Guard, state, timeout and replay checks. Reuse unrelated accepted build/test evidence.
3. Regenerate overlay/input hashes after the final changes. Build a complete ordinary Waveshare image with the same pinned toolchain and configuration. Separate test-only hooks from target code and record the actual tested source.
4. On COM8, check for any later reservation and identify the expected board before writing. Retain the current #043 recovery image and private state-dump reference. Use ordinary open_existing with the already-migrated fixture; do not rerun the #039-to-#043 migration or reset Guard state.
5. Run the updated ordinary image through the six-operation workload, changed Guard/timeout writes, cancellation, sibling progress, final drain and cleanup. One complete new ordinary run with twelve changed writes is sufficient for this correction unless it exposes a concrete remaining risk. Verify the matched image/ELF and perform independent UART replay. Record the resulting fixture revision rather than assuming it.
6. Preserve the 500 ms local cancellation threshold and report requester lateness, heartbeat gaps, all overlap samples and resource results. Do not attach the old #043 image hashes or measurements to changed code.
No C6, eFuse, Secure Boot, flash-encryption, SD or COM14 work belongs to this task. A compatible runtime correction requires no partition-format change or erase.
Publication
Archive this assignment at docs/engineering/044-pr5-runtime-review-assignment.md and the result at docs/engineering/045-pr5-runtime-review-results.md.

Report each finding's disposition, the original failing interleaving or counterevidence, the implemented ordering, focused regression results, final source and artifact hashes, resource changes and installed board state. Keep the #043 implementation/evidence identity explicit. New review artifacts must be separate from the original archives.

Commit and push normally to feat/client-state-runtime, update PR #5's description to the new report, and leave the PR open for follow-up review. Return the final head and a clean-worktree report. All repository text must remain English and UTF-8.
References
- PR #5
- Reviewed report #043
- Client maintenance actor
- Guard selection and final capture
- Storage coordinator and cleanup
- Existing session host test