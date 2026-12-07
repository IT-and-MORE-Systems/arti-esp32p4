# Source provenance

The four commits below were reconstructed from Git objects on the accepted SimpleGo branch. Each is a snapshot of the four explicitly selected sibling experiment paths at that point. Original commit messages, author/committer identities and dates are retained. The final import also includes the accepted root LICENSE and CONTRIBUTING.md. These two files record the source project's terms and workflow. The standalone build instructions are in the [root README](../README.md).

| SimpleGo | Standalone snapshot |
| --- | --- |
| 74d593ea19403a62c930faa5dcb0f408d892d617 | 4c18bf2ef24cbe140479f9620c708f66c8ea9fa4 |
| d41806e088d6f8ceead8b41c8eab564c2ea51242 | 93dfc627aa3043f5445a83735bdf372a166a8c5e |
| b289320bd96e78a5b3b98a8c662cde80699ef894 | b94fb81f4b13b0653570448602a0c0a80ef1ebd4 |
| 4ee1e391c66a862c43bcc7a1a42eaa3b2624821e | 542345ebe6bee2fbb179df77e39f04039a3834d7 |

[Transfer manifest](transfer.json) lists all 44 inputs from the accepted tree with original and destination paths and SHA-256 of Git blob bytes. Git LF text was exported directly, bypassing Windows checkout conversion. The ZIP was read and hashed as binary. Current attributes enforce LF on text and binary handling on ZIP. The four experiment READMEs were then edited for standalone setup and immutable historical references. Their original bytes remain in the imported commits. The four patch files, lockfile deltas, source overlays and binary feature archive match the accepted snapshot.

Run `python -B provenance/verify.py` from the root to verify imported objects and current build and license inputs. The edited contribution guide and experiment READMEs are checked against their original Git snapshots. Optionally add `--source <original-SimpleGo-checkout>` for independent verification against the published commit. Add `--lab <path>` to check the pinned upstream tree and generated source bytes. The [prepared-tree digest](prepared.json) was computed from the preserved clean #027 laboratory. It covers upstream tracked files and all files under crates, p4-deps, p4-image and p4-runtime-probe. Empty submodule directories have no file content. The digest hashes the UTF-8 sequence of sorted relative path, NUL, hex SHA-256 and LF for every file. Build outputs live outside these input directories.

The Waveshare extension verifies the current board inputs and adapted harness scripts against [waveshare.json](waveshare.json). Use `--lab <path> --board waveshare-pre3` or `--board waveshare-v3` to check the corresponding prepared tree. The default checks the historical Guition profile.

The [#025 constructor report](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/4ee1e391c66a862c43bcc7a1a42eaa3b2624821e/docs/engineering/outgoing/025-arti-embedded-state-and-link.md) and [#027 resource report](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/4ee1e391c66a862c43bcc7a1a42eaa3b2624821e/docs/engineering/outgoing/027-arti-p4-runtime-and-resources.md) remain available at the accepted revision. Historical feature graphs, ELF and image identities, paths and SG27 records identify those builds. Local evidence archives are external to this repository.
