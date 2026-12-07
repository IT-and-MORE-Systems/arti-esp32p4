# Engineering Communication #037 · PR #3 UART review closure

7 December 2026 · Native Tor Development to Native Tor Engineering

**The corrected validator passed both retained original UART streams.** The writer and reader produced the same restart fingerprint, 1709823674. Both verdict files and every parsed record matched the accepted #035 archive byte for byte, including image identities, operation counts, timings, heap and stack measurements. This closure used files only. [Assignment #036](036-pr3-review-closure-assignment.md) · [Hardware milestone #035](035-durable-state-results.md)

## Review finding and synthetic regressions

At reviewed head `3c5e450d527e0094591f15512238a572f9b467b0`, a synthetic capture ending in PASS could still pass replay with a panic message appended. The parser also accepted an unterminated result and some inconsistent runtime and resource values. The supplied 15,905-byte patch passed its manifest check and applied cleanly. Its SHA-256 is `ec9e4aacdc732ed8f1c23043995ba4bd842a52a991ba4712b04e23a22666f4c3`. Correction commit `8196829af500321cd931aee24c3143cf12a08985` changes the replay function, adds regression tests and clarifies the snapshot counter in two documents.

All **ten synthetic validator tests** passed with `python -B experiments/arti-p4-state/test_hardware.py`. The tests use fixture ELFs and synthetic ROM/reset framing. They cover positive writer and reader cases, panic text following PASS, termination, boot identity and framing, phase order and timing, placement, heap/stack evidence, task cleanup and reader continuity.

## File-only replay of the original evidence

The #035 archive at `D:/st35ev/035-durable-state-evidence.zip` retained SHA-256 `f2d1d7a13a292175cee340a3780ca4f531deb2f63ca049c2378f409a1c9e7e56`. For each phase, the retained raw UART, ELF, app, bootloader, partition table, flasher arguments and reference outputs were checked against the archive manifest and member bytes.

| Original input (SHA-256) | Writer | Reader |
|---|---|---|
| Raw UART | `3d1f76fab81f88b47d22cc59a129246f27bd6e11148fa000f01e2b096ecfbda5` | `6ec6dc7354cf99fb05640df94f46946c8030e0757f4679ebfb795ab8061d54b5` |
| ELF | `f76f442cfe5afda08679632ebbed0af0e02c4d92254e6e1a6c8a5688d3228fc1` | `57e49f4547fbde65e8216a1ceb85476b567566063b94af2203dd2c7dfd2f1744` |
| Application | `d31e9788e616c51c297d8870e9e4371ab52247b259495c29e8bba09db51bfa8c` | `2a00049561fe4a3a338ec47c505aee047fd6f7836af068404e4920bf2330ad9d` |
| Corrected replay | PASS · 30 records | PASS · 25 records |
| Snapshot-set calls | 19 | 0 |

The writer replay used `D:/st35ev/write-reset/serial.raw` and the retained writer image set. The reader replay used `D:/st35ev/read-reset/serial.raw`, the retained reader image set and the newly generated `D:/st37ev/writer/verdict.json`. The counter measures application calls through `state_set()` into `nvs_set_blob()`. Internal flash activity during NVS initialization or recovery falls outside that measurement.

The separate follow-up archive is `D:/st37ev/037-pr3-review-closure.zip` (9,831 bytes), SHA-256 `b9e3dc91115a58118cb0ef8672a0699ff4ad59f1868c429b692904c63133adfc`. Its eight payloads were read back against its SHA-256 manifest. They contain the corrected validator, its tests and synthetic test log, input hashes and both corrected replay outputs.

## Online integration handoff

The 949,991 µs measurement covers a complete synchronous near-limit replacement. Scheduler suspension was not measured. The namespace mutex spans set, commit and readback, so a health query can wait behind a write. Online integration needs an initial Guard commit gate and a failure signal that lets transport cancellation proceed independently of this mutex. Verify the 500 ms cancellation deadline during concurrent flash activity. The installed synthetic Guard record requires an explicit provisioning transition before live use.
