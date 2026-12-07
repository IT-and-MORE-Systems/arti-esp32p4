# SimpleGo Engineering Communication #050
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: PR #6 review accepted; documentation closure and regular merge

## Routing

| Setting | Instruction |
| --- | --- |
| Chat | Continue the existing Codex chat for #048 |
| Model | GPT-6.2 Astra |
| Reasoning effort | Medium |
| Repository | IT-and-MORE-Systems/arti-esp32p4 |
| Branch/worktree | Existing feat/platform-services worktree |
| Accepted implementation head | 7d1174cbc9ba9f0936918e8d13f85983d18b7f85 |
| Reviewed main base | f63e8d460bb508643424b65069701db0556096c6 |
| Result | Documentation closure, regular merge of PR #6 and report #051 |
| Hardware | This closure requires no device access |
| Language | English in the repository; German in conversation with Sascha |

## Review decision

No blocking finding remains in the reviewed #048 implementation. PR #6 is accepted for a regular merge on the reviewed base, with only the documentation closure described below added to the accepted implementation before merging.

This acceptance covers the standalone offline platform probe and its entropy/time integration. Live transport/TLS, phone integration and autonomous production time acquisition remain outstanding.

## Accepted implementation properties

### Entropy and the rand 0.8 correction

The provider establishes one hardware owner and completes its 512-byte startup window before READY. Repetition and proportion state survive chunk and caller boundaries. Zero-length fills touch nothing. Fatal failure clears the complete failed destination, including bytes copied before a later block failed, and invokes the nonreturning target-wide stop while holding the provider mutex.

Consumer interception and raw source acquisition use different entry points, avoiding wrapper recursion. The source, feature graph, published caller inventory and counted probe cover the selected getrandom families, ThreadRng initialization, native/std seeding, the SQLite callback and an Arti Ed25519 operation. Cached generators are fenced by stopping/resetting the application, not by pretending every cached byte consults the pool.

The rand 0.8.8 change is appropriate: the locked archive is hash-verified and exactly two complementary cfg expressions select upstream's existing no-fork implementation for ESP-IDF. Hosted fork-aware platforms retain upstream behavior. There is no global pthread stub or swallowed pthread failure.

The compile-only core adapter preserves the frozen declarations. Cross-component failure notification from the future core pool remains an integration requirement; a seed shim alone does not close that gap.

### Calendar owner and actual consumers

One mutex protects the UTC/monotonic anchor, provenance, validity and checked generation. The calendar advances from monotonic elapsed time. Manual trust requires the explicit development policy. Network and TorVerified values remain evaluation estimates; RTC trust requires an already trusted owner plus continuity attestation.

The new offline runtime checks admission before executor construction and validates the same generation before returning. Its actual wallclock reads the owner. UTC interval evaluation checks the actual runtime trait, then verifies trust/generation when publishing the result. SQLite uses the same owner, performs checked Julian conversion and leaves output untouched on unavailable/untrusted time.

Revocation retains a best estimate for infallible internal reads while rejecting new admission and stale-generation results. Overflow likewise makes admission invalid. Monotonic waits and cancellation remain independent of calendar changes.

The interval result represents evaluation at its read point plus generation validation at publication. It does not re-evaluate natural interval expiry without a generation change. A future live consumer requiring validity at actual use time must enforce that separately.

## Independently verified evidence and limits

Review fetched the published source and text evidence at the accepted head. All eleven preparation-manifest inputs, both frozen headers, the manifest itself and all eight recorded driver hashes match. The PR contains no changes to historical #043/#045 implementations or evidence.

Six supplied C health cases were executed against the exact provider source using Linux GCC with a small pthread-backed compatibility layer for the Windows exclusive SRW lock. Cold use, startup failure, partial-fill clearing, repetition cutoff and proportion cutoff reached their expected fatal outcomes; reference-window rollover succeeded. This validates the C algorithm and is not a native Windows or FreeRTOS run.

The actual UART/sequence verifier logic regenerated the three committed verdict files byte-for-byte, and all nine mutation oracles rejected their inputs:

| Capture | Bytes | Records | SHA-256 |
| --- | --- | --- | --- |
| Ordinary | 5,879 | 20 | 71e4d7c31de0e6661c76ec96bab3ffe42133a988fa987cf43b54488007d90aca |
| Injected fault | 9,400 | 12 | 48cf58b1cb6a4b951c615b0a8837acd70494f5b681756f608352b494209f8658 |
| Installed ordinary boot | 5,879 | 20 | e7cabd87eb7b988ae662c4d99b3069084ce72b2a53f495326a4a73e5f9eb3637 |

That local verifier execution supplied the recorded binary identities through explicit fixtures and omitted unavailable binary/layout checks. It is not an actual-ELF replay. The wrong-ELF mutation checked a mismatch against the other recorded identity.

The fault sequence contains both ThreadRng seed markers, the Arti crypto seed marker, one fixed fatal marker, one subsequent software reset and one held boot. No later operation record or normal success follows it. The ordinary captures contain the expected consumer sequence, two provider denials, zero allocator failures and zero protected storage calls.

| Ordinary UART measurement | Result |
| --- | --- |
| Entropy initialization and startup gate | 8,337 us |
| First measured 32-byte fill | 512 us |
| Monotonic worker interval during UTC changes | 98,097 us |
| Minimum free internal heap | 382,232 bytes |
| Minimum free PSRAM | 30,501,280 bytes |
| Main / worker sampled stack reserves | 12,680 / 23,296 bytes |
| Sampled task counts | 6 / 7 / 7 |

The final task sample is not a complete runtime-retirement proof. The public routing JSON uses LF; its CRLF representation matches the corresponding archived routing-file hash. This is a line-ending distinction, not a routing inconsistency.

Review did not rerun Rust tests, build a target, retrieve binary archives, access a device or inspect the private Guard partition. Those execution results, binary identities and the 262,144-byte partition comparison remain Codex's published/private evidence. The driver performs the stated complete comparison; the raw private contents were unavailable here.

## Preserve accepted identities

| Item | SHA-256 |
| --- | --- |
| Preparation manifest | 44d871cf9fb113e8295d99b0a2f6f5f8949b13388fb37a2eb37e038d0c20391a |
| Published regular application | 211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6 |
| Published regular ELF | 1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f |
| Published injected application | 4b04cef3beb201e26446519b05c620027783d92a4d38870b8fe8b4ac5236ad58 |
| Published injected ELF | 54801427eb8801b3e0015b95e69a63464e51b70e51c128867be8b4bb8905d446 |
| Published target archive | e6eb580fd1b49d2ecafe9568c8dbc6135d01b13ea6fa96238fcf11d7dd8304b8 |

The accepted head is a direct child of the reviewed main base. GitHub reports PR #6 open, mergeable and unmerged. At review time there are no attached commit statuses or check runs, and main still points to the reviewed base. Recheck applicable merge requirements at the final documentation head.

## Closure work

1. Confirm the current worktree, branch and fetched remote head. Inspect any advance beyond the accepted implementation before proceeding.
2. Archive this supplied Markdown at docs/engineering/050-pr6-platform-review-closure.md, preserving headings, tables and links. Add docs/engineering/051-pr6-review-closure-results.md recording acceptance, exact implementation identity, verification limits and closure checks. Update the PR #6 status in docs/ROADMAP.md and link the closure report. Keep live networking, core integration and production cold-boot trust explicitly outstanding.
3. Limit this closure commit to those three documentation files. Validate UTF-8, relative links and the diff. Confirm every other Git entry is unchanged from the accepted head, including source, tests, patches, contracts, input manifests, report #049, images, captures and historical evidence. Reuse accepted execution results. No target build, replay or hardware run is required for this documentation-only step.
4. Commit and push normally to the existing branch. Recheck the final PR head, base and applicable checks. Merge PR #6 with a regular merge commit and an expected-head condition matching the final documentation head. Preserve the feature branch and tested ancestry. Material changes to the base or implementation require assessment before this review acceptance is applied.
5. Fetch and verify the resulting merge. For this unchanged-base closure, the first parent must be f63e8d460bb508643424b65069701db0556096c6 and the second the final PR head. Confirm the merge has the final PR-head tree and origin/main points to it. Leave the feature worktree clean and synchronized with its own remote branch.
6. Return report #051, the final documentation/PR-head SHA, merge SHA, ordered-parent/tree verification, actual check status and clean-worktree result. Record final Git identities in the handoff reply without rewriting the report solely to embed its own commit hash.
COM8 remains at the regular #049 platform probe. The accepted private comparison reports Guard revision 42 preserved. Neither device port needs to be opened for this closure.

## References

- [PR #6](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/6)
- [Accepted report #049](049-platform-services-results.md)
- [Entropy implementation](../../experiments/arti-p4-platform-services/files/p4-image/main/entropy.c)
- [Time owner](../../experiments/arti-p4-platform-services/files/crates/tor-rtcompat/src/tokio/platform_time.rs)
- [Target-only rand adjustment](../../experiments/arti-p4-platform-services/rand_source.py)
- [Evidence directory](../../experiments/arti-p4-platform-services/evidence)
