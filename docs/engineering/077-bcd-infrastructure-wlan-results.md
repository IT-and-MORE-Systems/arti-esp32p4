# Engineering Communication #077 — B, C and D over the infrastructure WLAN

**held (B) and linger (C) passed over the infrastructure WLAN path. channel-loss (D) failed on its first leg, before any station loss.**

- **held** ran with its archived #060 image unchanged. Both connections opened without retransmission, the preparation echo arrived and the software-held cancellation returned in 10.2 ms. The unrelated echo completed in 5.7 ms, well inside its 450 ms bound. Retirement left zero owners.
- **linger** entered the native semaphore wait for the first time in this series, with deferred close and close rc 0. Its unrelated echo completed in 52.6 ms.
- **D** completed TCP and TLS 1.3, and the peer offered its link-handshake cells. The board then never acknowledged the segment that carried them, nor any retransmission of it. The device reported link deadline 33. The first unobserved step is the device's receipt of the peer's VERSIONS/CERTS cells (link progress 2).

All six authorized admissions were reserved, two per case, in the order held, linger, channel-loss. No stop rule fired. Ordinary #049 recovery passed after every case.

These are new results, and the historical verdicts stand unchanged: B remains FAIL at preparation, C remains NOT_STIMULATED, D remains FAIL, and the historical E verdicts keep their original scope. The images predate the #070 Hosted RPC lifetime correction. [Assignment #076](076-bcd-infrastructure-wlan.md) · [Infrastructure-WLAN echo, #075](075-infrastructure-wlan-echo-results.md) · [Original cases, #063](063-seven-admission-results.md)

| Case | Verdict | Device (rc) / matched replay | Peer events | Reserved / observed / accepted | Recovery |
| --- | --- | --- | --- | --- | --- |
| held (B) | **PASS** | PASS (0) / PASS | accept, prepared, accept, echo | 2 / 2 / 2 | PASS |
| linger (C) | **PASS** | PASS (0) / PASS | accept, prepared, accept, echo | 2 / 2 / 2 | PASS |
| channel-loss (D) | **FAIL** | FAIL (33) / FAIL; matches the `early-link-deadline` schema | accept, offered; then connection reset | 2 / 1 / 1 | PASS |

An opening is a distinct TCP stream that the board started with a SYN. D's second reserved admission was never used, because the first leg ended before the station-loss step.

## held and linger

Device values are in microseconds unless stated. The bounds are the unchanged acceptance thresholds of the matched replay.

| Measurement | held | linger |
| --- | ---: | ---: |
| Handshake on the host, progress / stressed connection (ms) | 8.302 / 3.301 | 142.312 / 2.594 |
| SYN-ACKs per connection / retransmitted segments | 1 / none | 1 / none |
| Device TCP setup | 24,841 | 157,555 |
| Preparation echo, device (connection to echo received) | 10,401, rc 0 | 15,437, rc 0 |
| Preparation echo, host (board `P` to peer `P`, ms) | 0.120 | 0.140 |
| Cancellation return (call to return) / due to return, bound 500,000 | 10,219 / 15,206 | 10,222 / 29,017 |
| Short wait / readmission / charged worker | 34 / denied / 1 | 34 / denied / 1 |
| Heartbeat maximum gap / beats | 30,086 / 3 | 30,287 / 2 |
| Unrelated echo, bound 450,000 | 5,700, rc 0, within bound | 52,633, rc 0, within bound |
| Native wait (deferred close) | — | entered, 3,280,227; 10,880 B written; deferred 1; close rc 0 |
| Retirement / remaining owners | 865,508 / 0 | 3,247,437 / 0 |

**held, host timeline** (ms from the first SYN):

1. The progress connection completed its handshake at 8.302 ms.
2. The board sent `P` at 13.925 ms and the peer echoed it at 14.045 ms.
3. The stressed connection opened at 46.019 ms and completed its handshake at 49.320 ms.
4. The measured exchange on the progress connection went out at 170.385 ms and was echoed at 170.534 ms.
5. The board closed the progress connection at 183.522 ms with FIN.
6. It closed the held stressed connection at 967.053 ms with FIN, and reset it at 1,069.088 ms.

**linger, host timeline:**

1. The peer answered the first SYN at 0.158 ms. The board's handshake ACK followed at 142.312 ms, without any retransmission.
2. `P` went out at 147.550 ms and was echoed at 147.690 ms.
3. The stressed connection opened at 197.499 ms.
4. The board wrote 5,120 bytes into the peer's deliberately small 2,048-byte receive buffer until the window closed at 250.552 ms, then probed the zero window at 1,742.625 ms.
5. The measured exchange was echoed at 592.952 ms, while the stressed socket was still lingering.
6. The stressed connection ended with a board reset at 3,751.851 ms, about 3.5 s after it opened. This is consistent with the three-second positive-linger policy. The progress connection was reset at 3,859.884 ms.

In both cases the peer validated the board's station source in the Ethernet subnet before reading.

## channel-loss (D)

| Step | Leg 1 | Leg 2 (replacement) |
| --- | --- | --- |
| TCP | 29,881 µs; host handshake 9.813 ms, one SYN-ACK | not reached |
| TLS | 57,410 µs, TLS 1.3, certificate 1 | not reached |
| Peer VERSIONS and certificates offered | yes, 15.5 ms after peer TLS ready | not reached |
| Device link progress | 1 only | not reached |
| Certificates verified / authenticated / client NETINFO | no / no / no | not reached |
| Heartbeat maximum / retirement / remaining owners | 34,727 µs / 25,505 µs / 0 | — |
| Station loss requested / observed / reassociated | not reached | — |

Times are host milliseconds from the first SYN:

- **0.000–22.3 ms:** the handshake and the TLS exchange up to the server flight. The board acknowledged everything.
- **82.968 ms:** the peer's 255-byte record. The board acknowledged it only at 237.299 ms (relative ACK 1,279).
- **83.121 ms:** the peer handed its link-handshake flight to the host stack as one 1,477-byte segment starting at relative sequence 1,279. Segmentation offload may split such a segment on the wire.
- **From 312 ms:** the peer retransmitted that data at 312.121, 613.339, 1,218.667, 2,433.456, 3,634.483, 4,835.750 and 7,244.623 ms. The segments were 1,440 bytes and, from 2.4 s on, 536 bytes.
- **Outcome:** the board never acknowledged past 1,279 and sent nothing further that reached the capture: no FIN and no RST. The peer's stack eventually reset the connection, and the fixture recorded `ConnectionResetError` after `offered`.
- **Device:** the device retired its workers to zero owners and reported link deadline 33.

The device transcript is a complete and well-formed sequence of the existing `early-link-deadline` replay schema, observed failure 33. Its UART shows no allocation failure and no protected storage call.

**First unobserved step:** the device's receipt of the peer's VERSIONS/CERTS cells (link progress 2). On the wire, the last observed board action is its ACK of relative sequence 1,279. The board never acknowledged the segment carrying the cells, or any retransmission of it. This report does not attribute the loss to any component.

**Release condition.** The tether witness used in #062 does not exist on this path. #076 changed the fixture's release of D's first leg to the device event `station_loss_observed`, or a real EOF. Independent departure is UNAVAILABLE. This run never reached the station-loss step, so the new release condition was **not stimulated**.

**Relation to earlier results.** In #062, over the hotspot, D's first leg authenticated and the replacement leg failed. Here the first leg failed over the path that passed #074, held and linger. This fits the #075 addendum note that D may have a cause independent of the hotspot handshake pattern; #053 had already recorded replacement timeouts before any hotspot campaign.

The pattern resembles the hotspot symptom: the board stops acknowledging a peer data segment while it keeps acknowledging earlier ones. Here, however, the affected segment carries a multi-kilobyte flight, whereas every peer-to-board data segment in held, linger and #074 carried one byte. This is an observation, not a cause.

**Proposed next test (not run).** Run one positive channel case over the same path, first leg only, with the channel image rebuilt with the #066 SG64 receive instrumentation and no other change. That test would show whether the peer's link-handshake segments reach:

- the first tuple-matched SDIO hook,
- lwIP's accepted-data stage,
- the TLS reader.

That would separate radio and Hosted delivery from the P4 stack. It needs a new build and one admission.

## Images and runner

No image was rebuilt. Before any serial access, the runner extracted each image from its in-repository archive, then checked it:

- the archive hash;
- every member against the archive;
- the application and ELF digests fixed by #076;
- the ELF digest embedded in the application;
- the #060 and #055 artifact manifests, including sdkconfig;
- the factory layout.

The images predate the #070 Hosted RPC lifetime correction. That correction is therefore not part of these results.

| Case | Archive | Application SHA-256 | ELF SHA-256 |
| --- | --- | --- | --- |
| held | review-060 `dfc73749…` | `aba38b79fbc535d471b78e4fe1dfe2daab47c408ea61bd6b21a15212c45d6aad` | `ffe9e0f7aec412ad769af0b3762c6e0a57f834faa5c7aaf44d5db624c1c6be8f` |
| linger | review-060 `dfc73749…` | `3b6eaddc171d58395d3a589dc5784ccacf31c426e2d6a8dffc4382aabc48b7f8` | `60a3636c7e0ba2a7c72d200e7eeb43d509b008be14499cb5fad438c6cbb58a91` |
| channel-loss | review-055 `55c4c60f…` | `7205513893f128789243d7b5bb11eb60978e54ac74305a3fec24dcb6a0e0af11` | `6266bc5d5d350a4a56a2dd6dc04df953871755dd2f6f412cc24c93290b3ab525` |

The runner, [infra_cases.py](../../experiments/arti-p4-network/rxdiag/infra_cases.py), extends the #074 runner in a separate module, so the published #074 runner stays byte-identical. It reuses:

- the #074 adapter, endpoint and peer-side Ethernet recorder;
- the COM8 installation and #049 recovery;
- the controlled fixture (`channel_fixture.Peer`);
- the matched replay (`replay.validate`).

Device deadlines (252 s), fixture duration and every replay threshold are unchanged. The runner refused uncommitted sources. All three cases ran from host checkpoint `b58479a`. The analysis was then extended in `02fed3f` to record the matched early-failure schema of a failed D transcript; it does not change any verdict. Sixteen focused controls cover:

- the ledger limits and case order;
- wrong and tampered images;
- the stop rules: a failed preparation in held or linger halts, a failed recovery halts, a failure after preparation continues;
- the new release condition.

The existing suites still pass. [Controls](../../experiments/arti-p4-network/rxdiag/test_infra_cases.py)

## Admissions, path, capture and recovery

The separate #076 ledger holds three reservations of two admissions each. Each case's pair was reserved atomically, immediately before the RAM-only provisioning frame, after the peer, the Ethernet recorder and the UART reader had been armed. Each reservation required the previous case to be concluded with verified recovery. The ledger records three outcomes, with recovery verified and preparation true for held and linger, and no halt. Its SHA-256 is `6cb57547…`. The #058, #062, #066, #072 and #074 ledgers and the WLAN credential file kept their hashes. No public relay was contacted.

The path is the #074 path:

- Windows Mobile Hotspot off;
- the board on the infrastructure WLAN, using the existing privately stored credentials;
- the peer bound to the numeric Ethernet address and validating the board's station source.

The inventory equalled #074's and the live adapter's. The serving access point, band and BSSID are UNVERIFIED. The Windows Firewall stayed in its pre-existing state, disabled, and no rule was added.

**Capture coverage is peer-side only.** The capture was continuous with zero drops: 25, 39 and 33 frames to or from the station MAC. It makes no whole-device and no no-leak claim. Raw captures, full UART logs, private manifests, peer records, addresses, ports and backups remain private. [Observations](../../experiments/arti-p4-network/review-076/observations.json) · [Manifest](../../experiments/arti-p4-network/review-076/manifest.json)

Preflight on COM8 confirmed the P4 v1.3 identity, 32 MB flash, the accepted table, the installed #049 application and all 262,144 Guard bytes, which were backed up privately. Each case wrote only the factory application slot and verified it by readback. After each case:

- the #049 application was restored;
- readback verified it, the partition table and all 262,144 Guard bytes;
- the recovery boot reported the #049 ELF, PASS and zero protected storage calls.

COM14, the C6 firmware, eFuses, Secure Boot, flash encryption and the UniFi infrastructure were not touched.

## Conclusion

On the infrastructure WLAN path, the archived held and linger images passed their complete matched lifetime checks. linger reached the native wait that #062 never stimulated.

D failed before its station-loss step: the board stopped acknowledging the peer's link-handshake flight. Its first-leg failure therefore cannot be explained by the hotspot path alone.

These are single runs per case, with images that predate #070, peer-side capture and an unverified serving AP. They add new results and replace no historical verdict.
