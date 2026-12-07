# SimpleGo Engineering Communication #047

## PR #5 review closure

Engineering Communication #046 accepted both fixes at `3d85c2709ce0ddc4134539c710ebbe545a813762` on main base `2b8042ccaa097bfc343b566c94b8bb7b2dc144ca`. The follow-up review found no remaining blocker and authorized a regular merge with the three-file documentation closure. The acceptance covers the offline client lifecycle, independent local operations, maintenance and durable state. Trusted entropy and time, live Tor networking and the integrated messenger memory budget remain open. [Review decision](046-pr5-follow-up-review-closure.md) · [Roadmap](../ROADMAP.md) · [PR #5](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/5)

| Finding | Accepted behavior |
| --- | --- |
| R1 · Maintenance timer starvation | Once the current dispatch and its accepted storage work finish, a due timer runs before the next ordinary trigger. Both periodic component captures run before the interval restarts. Storage latency still governs elapsed time. |
| R2 · Final Guard persistence | Insertion of the final-snapshot marker in the monitor FIFO sets the cutoff. The daemon applies earlier reports before taking the snapshot and retires the receiver at the marker. Close revokes operations promptly. Final persistence, writer join and namespace cleanup precede `Closed`, including when the caller drops the drain receiver. |

## Verification scope

The independent reviewer inspected the actor, Guard adapter, four real-path regressions, reviewed-behavior patch and coordinator ownership. From the published UART and text artifacts, the reviewer reproduced all 35 #045 records and their row verdict byte-for-byte, verified overlap for every waiter and its five surviving siblings, and rejected all seven mutations. The reviewer also reproduced both #043 record/verdict pairs, rejected the seven historical ordinary mutations and checked the recorded source and tooling identities. [Independent review](046-pr5-follow-up-review-closure.md)

The 21 passing top-level Rust tests, four expected failures with the reviewed behavior restored, target build, board run and replay against the archived ELF were executed for #045. This closure reused them. The independent review compared the UART ELF identifier with the published manifest. The closure checked the stored binary identities directly by hashing the accepted archive and its application and ELF members. [Execution report](045-pr5-runtime-review-results.md) · [Validation logs](../../experiments/arti-p4-session/evidence-045/045-validation-logs.zip)

## Retained target evidence

The measured ordinary image on Waveshare COM8 ended at Guard fixture revision 42. All twelve cancellation calls, waiter completions and post-cancel deliveries to the five siblings preceded their respective NVS set exits. Maximum planned-due-to-waiter time was 18,919 µs, actual call-to-waiter time 14 µs, heartbeat gap 46,216 µs and NVS set duration 866,799 µs. The run recorded 175 sibling deliveries and a 31,567 µs final drain. Phase 31 had 338,380 free internal bytes and 29,243,144 free PSRAM bytes, respectively 28 and 4,096 fewer than #043. The application grew by 4,160 bytes. Both device ports stayed closed during this documentation task. [Ordinary verdict](../../experiments/arti-p4-session/evidence-045/ordinary-verdict.json) · [Original #043 measurements](043-client-state-runtime-results.md)

| Accepted artifact | SHA-256 |
| --- | --- |
| Session overlay manifest | `aa6883c3ce60d55c6bd49c2e6322df0af572b4ab4b7efb3b3c0615930cac3aa4` |
| Ordinary UART, 17,569 bytes | `f755e2b9048d825e80b6cc62030f37ca2c999bae499b0a873a6562b660733262` |
| Ordinary application, 2,757,504 bytes | `ec5e2d40048357d567c6e5887bbbe83cf2ab3e785042bd4797e89260498b2140` |
| Matched ELF | `fa92ca1c7b04e8190c163a45e966e04660a98ce5388b885966b054ab378fa96d` |
| Target archive | `3979faaef0161fe94a41690b9f73e6d48f363c286ab0f23749b2ef8335b4314f` |

## Closure checks

The clean feature worktree, fetched feature branch and PR head matched the accepted implementation. The fetched main branch and PR base matched the reviewed base. The closure diff contains the #046 assignment archive, this report and the roadmap status update. The archive preserves the wording of the supplied text attachment and renders its headings, tables and references in Markdown.

Strict UTF-8 decoding, relative-link resolution and the staged diff check passed. The Git tree comparison against the accepted commit confirmed identical entries for every other path, including runtime sources, tests, patch, overlay and input manifests, #043 and #045 reports, and both evidence directories. The handoff records the final PR head, GitHub check status, merge commit and its ordered parents.
