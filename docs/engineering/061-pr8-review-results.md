# Engineering Communication #061 — Offline PR #8 review results

The held case ran out of time during connection setup. The linger case reached the peer, which sent the requested byte back. The evidence ends short of showing when the device application could read that byte. The #060 candidate separates setup from the measured exchange and preserves the 450 ms bound. Both candidate profiles built and passed their linked-image audits. Hardware gates B, C and D retain their #059 failures. Overall E remains INCONCLUSIVE. [Assignment #060](060-pr8-review-follow-up.md) · [Historical results](059-local-hardware-results.md)

## Historical source recovery

The #059 manifests identify 12 distinct host-source SHA-256 values across seven cases. All 12 were recovered byte for byte. Recovery used the accepted Git blobs and the original write and edit operations recorded in the #058 implementation chat. The edits were replayed against their historical inputs in a separate directory. Each archived member's path contains the digest of its unmodified bytes. The [byte inventory](../../experiments/arti-p4-network/review-060/historical-sources.json) maps those members to the cases that recorded their hashes. The [source archive](../../experiments/arti-p4-network/review-060/059-executed-host-sources.zip) also contains three earlier runner variants identified from the launch history.

| Source | Recovery and relationship to reviewed head `567cc26` |
| --- | --- |
| Station validator | `181bf06ca60459ebb01df50d259f4c0e09ba69a42c882c68d938cdc8f7544856`. The original write left 46 LF-only endings and one final CRLF. Normalization gives the reviewed source. Neither uniform LF nor uniform CRLF reproduces the execution hash. |
| Held-case runner | `d7d4ab9ec6fffa8047045e95240c218cd78598327bdde098d1ecbd64cfd61d23`. All 354 line endings were CRLF. Source differences from the reviewed runner remain after normalization. |
| Held and linger fixture | `5f20dfd19025b829c136b780f100fb74ce8e50261e1350bdd0e25721d0023d2e`. Converting the reviewed fixture to CRLF reproduces all 223 endings and the recorded digest. |
| Pending-loss and authenticated-loss fixture | `6ffc3cc1999ff0630cfae5667464e38641b97978efd237ec46e4b2f21252c0a2`. This was the version that waited for TCP closure after NETINFO. The Windows station-departure correction was applied after the authenticated-loss case. It was present during the later stress cases, which exercised other branches. |

Cold, positive, identity and pending-loss recorded their fixture identities without a complete host-source manifest. The original edit and launch order also identifies the runner present at each launch. Those four runner-to-case associations lack a contemporaneous runner digest. The other three match their recorded runner digest. [Runner launch history](../../experiments/arti-p4-network/review-060/runner-launch-history.json)

The only change to #059 replaces Windows-1252 byte `97` at zero-based Git blob offset 9134 with the UTF-8 bytes for the same em dash. The reviewed commit retains the original blob. Its UARTs, capture files, manifests, receipts, failed outcomes, binaries and ledger were retained.

## Stress failure diagnosis

Times in the table are milliseconds since the first fixture-directed SYN in each capture. All wire events use the Windows packet clock. Device durations below use the device monotonic clock. The role order follows the recovered historical fixture. The [per-packet timeline](../../experiments/arti-p4-network/review-060/059-flow-timelines.json) includes direction, relative sequence and acknowledgement numbers, TCP flags, data length, retransmission indications and a comparison with the expected one-byte exchange.

| Case and flow | Handshake and data | Cleanup observed |
| --- | --- | --- |
| Held, stressed | SYN 0.000, SYN-ACK 0.097, final ACK 1206.941. Both handshake directions retransmitted. No application byte on this flow. | Board FIN 2096.302, peer ACK 2096.378 and peer FIN 4379.070. |
| Held, unrelated | SYN 1311.884, SYN-ACK 1311.968, final ACK 4377.955. Two further SYNs and two further SYN-ACKs. Handshake span **3066.071 ms**. Neither an application request nor an echo appeared. | Board FIN 4378.515, peer ACK and FIN, board RST 4459.929. The fixture recorded two validated accepts, zero echoes and one error. |
| Linger, stressed | SYN 0.000, SYN-ACK 0.121, final ACK 1227.575 after handshake retransmissions. Data, a repeated segment and a late one-byte probe followed. | The final observed board RST was at 4721.175. The device separately recorded a deferred native close, 5760 bytes submitted and close status zero. |
| Linger, unrelated | SYN 1597.967, SYN-ACK 1598.055, final ACK 1872.916. Request 1878.692 and matching peer echo 1878.813, **0.121 ms** apart. The fixture recorded the echo and zero peer errors. | Peer FIN 1878.866. Board FIN 2072.720 still acknowledged relative sequence 1. The peer retransmitted the echo with FIN at 2503.870 and 3385.184. Board RST 3685.248. |

In held, the SYN-to-final-ACK interval alone exceeded the entire device connect/write/flush/read allowance. The missing request is consistent with the caller abandoning setup. In linger, Windows emitted the correct reply. The board's `stress_io=0` and terminal 64 show that the full exchange failed the device check. Network delivery delay, the device receive path and deadline expiry remain unresolved within that combined operation. The original sources recorded no per-phase timestamps that isolate scheduling or station validation as the cause.

Held recorded 2322.319 ms from controller release to final retirement acknowledgement. The original diagnostic waited for its shared provider's active count to reach zero. The unrelated native connect could remain charged after its caller timed out. On the packet clock, its final handshake ACK came 2281.653 ms after the stressed socket's board FIN. This supports a contribution from outstanding unrelated work. The original evidence cannot assign the full device interval to either worker or equate FIN time with worker retirement.

## Candidate behavior and focused verification

- The fixture accepts a broken pipe through the same lifecycle checks as EOF or reset. An injected first-leg broken pipe allows pending-loss reaccept. A broken pipe before the identity case offers certificates fails. The Windows silent-first-socket case still requires either actual closure or the device loss report and matching, timely station departure. The Linux broken-pipe defect is separate from the historical Windows wait for EOF.
- For a future hotspot identity-negative pass, the runner requires the observed-station policy. The peer records validation, successful TLS and certificate offer. Matched UART replay requires the board's identity-rejection event and retirement. The peer must observe closure before client NETINFO. The old identity reservation stopped at station admission.
- The first of the two stress connections now establishes and validates the unrelated stream with a preparation byte. A different byte measures write, flush and reply on that same stream while the second connection's worker is charged. Setup, validation, measured phases, failure status, native semaphore entry/exit, close exit and retirement have separate measurements. Private peer records use role and elapsed microseconds. The test uses the exported diagnostic and retirement ABI, denied readmission and the heartbeat check. Each production stream adapter has its own provider counter, so the unrelated socket cannot satisfy the stressed-owner check.
- The measured exchange must complete within 450 ms, before release or native close exit, with the owner still charged. The candidate retains the three-second positive-linger policy for the owned test socket. Bounded waits retain the live network in one-shot quarantine on an unresolved owner. The canonical #055 image and its teardown policy remain the historical accepted artifacts.

Windows passed 19 local test groups, including the candidate image-matched replay, late reply, early release, wrong station, shifted capture, missing clocks and quiet-tail controls. Six fixture and witness tests passed on Linux/Python 3.12.3, including actual early closure, deterministic broken pipe and silent-socket reaccept. A Rust host control exercised the exported ABI with real loopback sockets. A 600 ms preparation delay and an 80 ms measured reply passed, a 620 ms reply failed with 64, and the next invocation reacquired successfully. These measurements qualify the host implementation.

## New analysis of the seven existing captures

Validator revision `17653ebd82990d7f6018282f0a2aca4d820f517e9a07e3675326a294222d0ff1` identifies the normalized source files in the [reanalysis manifest](../../experiments/arti-p4-network/review-060/059-reanalysis.json). Its result is independent of the original #059 verdicts. The analyzer opened the historical ledger read-only.

The candidate recorder obtains Windows process creation and exit FILETIME values and pairs wall and monotonic clocks for launch, readiness, provisioning boot, device terminal result, tail completion and completed stop. Validation allows 1 ms for packet timestamp precision and process-boundary rounding, and 50 ms disagreement between elapsed wall and monotonic times. It checks ordered finite timestamps, a five-second monotonic tail and all packet times against recorder life. Packets may precede readiness or arrive during shutdown. A quiet tail is valid. An absent device terminal result or missing process lifetime leaves recording coverage inconclusive.

| Case | #059 ingress verdict | Station association binding under #060 | TCP openings / reserved | Validated peer accepts | Application |
| --- | --- | --- | ---: | ---: | --- |
| Cold | INCONCLUSIVE | INCONCLUSIVE | 0 / 0 | 0 | PASS |
| Positive | PASS | PASS | 1 / 1 | 1 | PASS |
| Identity negative | INCONCLUSIVE | INCONCLUSIVE | 1 / 1 | 0 | FAIL |
| Pending loss | PASS | PASS | 2 / 2 | 2 | PASS |
| Authenticated loss | INCONCLUSIVE | PASS | 2 / 2 | 1 | FAIL |
| Software hold | PASS | PASS | 2 / 2 | 2 | FAIL |
| Native linger | PASS | PASS | 2 / 2 | 2 | FAIL |

All seven original receipts lack the recorder-lifetime binding. Revised recording coverage and the no-unexpected-egress verdict are **INCONCLUSIVE for every case**. The seven exports contain ten distinct observed openings and zero classified prohibited observations. The analyzer retains confidently attributed prohibited observations as findings when other coverage evidence is incomplete. In authenticated loss, the recorder observed both openings and the fixture corroborated one. The cold receipt still lacks the contemporaneous station-history digest, and the identity case still has its original lease mismatch.

## Prepared artifacts

Only the two affected ESP32-P4 stress profiles were rebuilt. The prepared source tree has 2596 files and SHA-256 `2d61042efc36859552a195701cce20f4d8d01d7f9c4bd209a35eedaa882fe1f7`. Both resolved sdkconfigs hash to `67bc94a148ea5e4c51ddd867992474ebe790de3ae973493274d98567ef54ae47`; their effective CMake profiles, Rust features, linked code and ELFs are distinct. Each build passed the pinned dependency/configuration and linked routing audits. The [artifact manifest](../../experiments/arti-p4-network/review-060/artifacts.json) binds these inputs, archive members and matched binaries. [Candidate images](../../experiments/arti-p4-network/review-060/targets.zip)

| Profile | Application SHA-256 | ELF SHA-256 |
| --- | --- | --- |
| Held | `aba38b79fbc535d471b78e4fe1dfe2daab47c408ea61bd6b21a15212c45d6aad` | `ffe9e0f7aec412ad769af0b3762c6e0a57f834faa5c7aaf44d5db624c1c6be8f` |
| Linger | `3b6eaddc171d58395d3a589dc5784ccacf31c426e2d6a8dffc4382aabc48b7f8` | `60a3636c7e0ba2a7c72d200e7eeb43d509b008be14499cb5fad438c6cbb58a91` |

## Hardware proposal for review

| Future case | Image | Proposed TCP admissions | Acceptance evidence |
| --- | --- | ---: | --- |
| Cold clock | Canonical #055 | 0 | Recorder and station-history binding from startup through terminal and quiet tail, zero application openings |
| Identity negative | Canonical #055 | 1 | Correct station, TLS and certificate offer, device identity rejection, closure before NETINFO |
| Authenticated loss | Canonical #055 | 2 | First authenticated session, evidenced departure, bounded replacement accept, verified NETINFO on the new generation |
| Refined software hold | #060 held | 2 | Prevalidated stream, fresh in-window echo, charged software-held owner, ABI, heartbeat and retirement evidence |
| Refined native wait | #060 linger | 2 | Same responsiveness evidence with confirmed real native wait and close exit under the declared policy |
| **Total proposed** | | **7** | Reserve complete cases, count failed attempts and keep the existing backoff. |

This proposal awaits a separate allocation. #060 used zero board connections, accessed neither serial port and made no network configuration changes. The #058 ledger remains fully spent, and the public campaign remains closed. The last verified installed state is #059's recovered ordinary #049 image with all 262,144 Guard bytes matched.
