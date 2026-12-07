# SimpleGo Engineering Communication #036

From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Close PR #3's UART acceptance gap and merge the reviewed offline persistence milestone

## Routing

| Setting | Instruction |
| --- | --- |
| Chat | **Continue the existing Codex chat: Native Tor #034 · Durable client state** |
| Model | **GPT-6.2 Astra** |
| Reasoning effort | **Medium** |
| Repository | `IT-and-MORE-Systems/arti-esp32p4` |
| Branch and worktree | Existing dedicated `feat/durable-client-state` worktree |
| Reviewed head | `3c5e450d527e0094591f15512238a572f9b467b0` |
| PR | https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/3 |
| Result | Applied review patch, corrected replay of original evidence, report #037, regular merge if acceptance succeeds |
| Device access | None required; this is a file-only correction and replay |
| Language | English in the repository and reports; German in conversation with Sascha |

## Review decision

The source review found no blocking defect in the offline durable-state core, NVS integration, actual constructor binding or real Guard-manager process-restart test.

One P2 acceptance-validator defect must be corrected before merging. The new `hardware.py` can accept a panic message after the final PASS record and can miss several incorrect runtime/resource fields. This was reproduced using explicitly synthetic captures based on the published records. It does not show that the archived hardware run failed.

The supplied patch fixes the validator, adds ten focused regression tests and clarifies the scope of the zero snapshot-set counter. It changes no target source, flash layout, captured measurements or build inputs.

## 1. Apply the prepared correction

The supplied review package contains:

- `PR3-review-fixes.patch`
- `PR3-REVIEW.md`
- This assignment
- The successful local synthetic-test log and the original-code negative-control log
- A file manifest

Patch SHA-256:

`ec9e4aacdc732ed8f1c23043995ba4bd842a52a991ba4712b04e23a22666f4c3`

Patch size: **15,905 bytes**.

Confirm the branch and current head. Preserve intervening work. If the branch has advanced, inspect the actual changes before applying the patch; do not reset or force-push.

Run `git apply --check`, then apply the patch with whitespace-error checking. It changes:

- `experiments/arti-p4-state/hardware.py`
- Adds `experiments/arti-p4-state/test_hardware.py`
- `docs/engineering/035-durable-state-results.md`
- `HARDWARE.md`

The code correction is limited to replay validation. Installation and serial capture remain unchanged.

From the repository root, run:

```powershell
python -B experiments/arti-p4-state/test_hardware.py
if ($LASTEXITCODE -ne 0) { throw 'UART validator regression tests failed' }
git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Patch whitespace check failed' }
```

All ten tests must pass. They use synthetic ROM/reset framing around the published JSONL and fixture ELF files. Label them as validator tests, not as a physical run or replay of the archived raw UART.

The original validator's failure to reject panic text was already demonstrated in the supplied negative-control log. Repeating unrelated Rust, Windows, SQLite or NVS-emulator tests is unnecessary for this Python/documentation-only change.

## 2. Replay the two retained original captures

Use the original writer and reader raw UART streams, matching ELFs, applications and retained flash layouts from #035. Resolve their actual locations from the existing evidence manifest. Do not generate UART input from the published JSONL.

The accepted local archive is `D:/st35ev/035-durable-state-evidence.zip`, SHA-256:

`f2d1d7a13a292175cee340a3780ca4f531deb2f63ca049c2378f409a1c9e7e56`

Verify the relevant retained inputs:

| Input | SHA-256 |
| --- | --- |
| Writer raw UART | `3d1f76fab81f88b47d22cc59a129246f27bd6e11148fa000f01e2b096ecfbda5` |
| Reader raw UART | `6ec6dc7354cf99fb05640df94f46946c8030e0757f4679ebfb795ab8061d54b5` |
| Writer ELF | `f76f442cfe5afda08679632ebbed0af0e02c4d92254e6e1a6c8a5688d3228fc1` |
| Reader ELF | `57e49f4547fbde65e8216a1ceb85476b567566063b94af2203dd2c7dfd2f1744` |
| Writer application | `d31e9788e616c51c297d8870e9e4371ab52247b259495c29e8bba09db51bfa8c` |
| Reader application | `2a00049561fe4a3a338ec47c505aee047fd6f7836af068404e4920bf2330ad9d` |

Create fresh output directories. Run the corrected hardware script in `--replay` mode for the writer, then the reader. Supply the newly generated writer verdict to the reader replay. Both must return PASS.

Verify that the corrected replay retains the same image identities, record contents, restart fingerprint, snapshot-set counts and resource measurements. Keep the original raw bytes and accepted archive unchanged.

The counter records `state_set()` calls into `nvs_set_blob()`. Zero calls does not establish that NVS initialization or internal recovery made no physical flash writes. The documentation patch makes that distinction explicit; use equally precise wording in the PR description and follow-up report.

If the corrected validator rejects an actual capture, preserve its reason and leave the PR open. Investigate the concrete mismatch rather than changing the validator to accept it. Missing original evidence must be reported, not replaced with synthetic evidence.

## 3. Record the closure and merge conditionally

Archive this assignment at `docs/engineering/036-pr3-review-closure-assignment.md`. Add `docs/engineering/037-pr3-review-closure.md` containing:

- The original review finding and the bounded patch.
- The regression-test result, explicitly identified as synthetic.
- The two original raw UART and ELF identities.
- Corrected file-only replay verdicts and confirmation that measurements are unchanged.
- The scope of the snapshot-set counter.
- The source commit and follow-up evidence locations.

Preserve report #035 as the original implementation/hardware milestone, with its precise counter wording and a link to the follow-up. Keep the original #035 archive immutable. A small separate follow-up archive containing the corrected validator, tests, replay outputs and hashes is sufficient; do not rebuild or duplicate the full target evidence unnecessarily.

Update PR #3 with the correction and results using a normal push. Preserve actual multiline text when updating its description.

Merge PR #3 with a **regular merge commit** only if:

1. The ten regression tests pass.
2. Both original raw captures pass the corrected replay with their matching artifacts.
3. The final diff contains only the reviewed implementation and this bounded correction/documentation.
4. Any repository-required checks are satisfied.

Retain the tested history and feature branch. Report the final PR head, merge commit and worktree status. No COM8/COM14 opening, reset, erase or flash is part of this task.

## Input to the next functional milestone

Do not change the persistence core to address future online behavior in this review-closure task.

The measured 949,991 microseconds describes a complete synchronous near-limit replacement. It is not a measurement of continuous scheduler suspension. The namespace mutex is held across set/commit/readback, so `health()` and several state operations can wait behind that write.

Before online integration, provide the initial Guard-state commit gate and a lifecycle/failure signal that does not make transport cancellation wait for the storage mutex. The frozen transport contract requires pending operations to complete cancellation within 500 ms. A storage worker alone does not establish that device deadline; concurrent flash/timing behavior will need a focused test.

The installed board contains deliberately synthetic state under `guards`. A later online experiment must handle its provisioning transition explicitly and must not silently erase or replace invalid established state.
