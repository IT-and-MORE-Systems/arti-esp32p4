# Engineering Communication #057 — PR #7 review closure

Engineering Communication #056 accepts F1 within its source-review and host-evidence scope. This closure accepts the experimental network-channel milestone with the hardware gates below. Full Tor client integration, transport READY and production security release remain future milestones. [Assignment #056](056-pr7-review-closure.md) · [F1 and F2 results](055-pr7-review-results.md)

## DMA sampling correction

The firmware queries total free DMA memory, largest free block and lifetime minimum separately, with logging between calls. A concurrent free can increase the largest block between samples. The parser now bounds that measurement by the independent internal-memory capacity of 786,432 bytes. The positive integer and lifetime-minimum checks still apply. Ordinary per-tier heap measurements come from one heap_caps_get_info snapshot and retain the largest-block-to-total-free bound.

| Verification | Result |
| --- | --- |
| Synthetic concurrent free | The regression changes only the final DMA block of an in-memory copy of channel-loss, using 210,000 bytes free, 220,000 largest and 208,332 minimum. With the original matched measured ELF and application, the reviewed parser rejected the largest value at its cross-sample bound. The corrected parser accepted the sequence as reconnect-link-timeout. |
| Negative controls | All 72 rejected as expected, including the trace-enabled oversized DMA largest-block measurement of 2**40. |
| Original matched replays | Five ordinary acceptance results, two reconnect-link-timeout results, one expected-fatal-stop and five recorded early failures with codes 33, 33, 32, 57 and 33. All 13 used their original UART bytes and matched archives. |
| Python | All three changed modules compiled. The standard-library verifier completed via python -B experiments/arti-p4-network/verify_evidence.py. |
| Preservation | Relative to reviewed head 185efacb7e9a558620c2b3e84885a91f36decc4e, the closure changes the parser, regression, verifier invocation and the two closure documents. Reports #053 and #055, historical evidence, firmware sources and artifacts, and the complete security roadmap are preserved. |

## Outstanding gates

Hardware execution of the corrected F1 source, board-level cancellation during an actual retirement stall, authenticated COM8 reconnect and independent whole-board traffic capture remain open. The twelve-attempt public campaign remains closed. This follow-up ran locally against retained artifacts.

Prepared before merge against accepted base 26315eb8d677ff3046bd6af1d624dc8d70c429cd. GitHub reported no required checks or check runs during the closure review. Local verification is recorded above. [PR #7](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/7)
