# Engineering Communication #067 — Two-case COM8 receive comparison

**Both profiles failed the ordinary one-byte echo.** The host captured the correct reply twice on each connection. Neither board run acknowledged it or recorded a one-byte inbound segment at the first tuple-matched Hosted/SDIO hook. In both runs, other segments on that same connection reached lwIP's checksum and active-PCB checks. The evidence narrows the missing reply to the interval between host-side transmission and validated P4 station-frame observation. The precise failing component within that interval remains unresolved. [Assignment #066](066-two-case-receive-comparison.md) · [Firmware review #065](065-tcp-receive-diagnosis-results.md)

| Dimension | C/lwIP | Rust provider |
| --- | --- | --- |
| Atomic reservations / distinct captured openings / validated peer accepts | 1 / 1 / 1 | 1 / 1 / 1 |
| Device terminal / exchange | FAIL, rc 72 / FAIL | FAIL, rc 72 / FAIL |
| One-shot peer | Received `P`, submitted `P`, observed EOF | Received `P`, submitted `P`, observed EOF |
| SG64 observation | GAP, 44 records, 0 lost, 17 missing requirements | GAP, 31 records, 0 lost, 18 missing requirements |
| Netif allocation or TCP rejection for reply | No attributed rejection or allocation failure recorded | No attributed rejection or allocation failure recorded |
| Native receive | 400 WouldBlock reads, maximum gap 14.858 ms, zero positive reads | 798 WouldBlock reads, maximum gap 5.236 ms, zero positive reads |
| Consumer / Rust queue | No positive C consumer read | No Rust queue insertion or positive consumer read |
| Endpoint policy / ingress coverage | PASS / PASS | PASS / PASS |
| Retirement | Normal cleanup, resource phase 6, zero protected storage calls | Normal cleanup, resource phase 6, zero protected storage calls |

### Receive evidence

Host packet times below are milliseconds from the first SYN of **each** connection. The Windows peer submitted its echo in 96 µs for C and 35 µs for Rust, measured around the host send call. The time from arrival of the request to the first captured reply was 0.236 ms and 0.079 ms respectively.

| Host packet event | C/lwIP (ms) | Rust (ms) |
| --- | ---: | ---: |
| First SYN-ACK / repeated SYN-ACK | 0.120 / 1,013.223 | 0.173 / 1,006.318 |
| Board handshake ACK / first `P` request | 1,031.366 / 1,034.790 | 1,012.324 / 1,018.194 |
| Peer `P` reply, ACK 2 | 1,035.026 | 1,018.273 |
| Board retransmission / peer pure ACK | 2,127.224 / 2,127.265 | 2,127.788 / 2,127.829 |
| Peer `P` retransmission, relative sequence 1 | 4,094.053 | 4,075.412 |
| Board FIN, still ACK 1 | 5,022.417 | 5,025.185 |
| Final board RST/ACK, still ACK 1 | 5,109.249 | 5,083.055 |

Each request-to-board-FIN interval was about four seconds (3,987.627 ms for C and 4,006.991 ms for Rust). The firmware enforces its combined send/reply deadline on the device clock. Neither image emits the exact start of that deadline. The host intervals measure packet events independently.

| Device observation, ms from SG64 arm | C/lwIP | Rust |
| --- | ---: | ---: |
| Local TCP tuple bound | 0.239 | 1.086 |
| Observed SYN-ACK sequence baseline at SDIO / netif | 1,137.899 / 1,137.933 | 1,131.172 / 1,131.206 |
| First native WouldBlock | 1,138.506 | 1,131.677 |
| Zero-data segment at relative sequence 2, SDIO / netif | 2,251.195 / 2,251.229 | 2,252.425 / 2,252.458 |
| That segment passed TCP checksum / matched established PCB | 2,251.264 / 2,251.267 | 2,252.492 / 2,252.495 |
| Probe recorded rc 72 after its exchange and cleanup | 5,146.500 | 5,147.222 |

C also recorded a late zero-data segment at SDIO at 5,146.104 ms. It passed the TCP checksum and matched a closing PCB. No SG64 row in either sample shows a one-byte SDIO segment, pbuf allocation or TCP/IP enqueue for that byte, a byte-specific TCP checksum/window decision, or relative receive advancement. The counts of missing requirements include downstream delivery and successful completion. Both SG64 end records were present with zero unfinished or overflowed slots. No explicit rejection was recorded. No allocation failures appeared in either device terminal.

Return code 72 alone allows timeout or I/O failure. Here the peer saw the request and sent the correct byte, the device recorded only WouldBlock reads and the exchange ran to the four-second bound. This supports expiry while waiting for the reply. The C failure reproduces without the Rust adapter. Neither sample provides evidence that the Rust consumer lost an accepted byte. A successful zero-data path establishes control-segment visibility only. The SDIO sequence derives from the observed SYN-ACK. The TCP decision hooks supply the independent checksum and PCB observations. Retransmitted copies cannot be paired individually across device stages, and callback returns can follow downstream events on another task.

### Capture and provenance

The peer bound the same discovered numeric hotspot address and port for both runs. Its out-of-band acknowledgement followed bind and listen. Both receipts place peer and recorder readiness before the diagnostic reset. A reserved case could send its RAM-only UART frame only after identity and storage acknowledgements. Each one-shot peer validated the accepted socket against the station mapping. An unfiltered Wi-Fi Direct capture before ICS, the sole tether client and DHCP/ARP bound the original station to each flow. The packet timeline accounts for repeated SYN-ACKs and retransmitted data within each opening. Raw captures, complete sanitized UART, private manifests, peer records, interface inventory and recovery backups remain private.

The C recorder covered 24.598 s from boot through tail, including 5.000 s after the device terminal. It captured 30 frames, 29 station-mapped. Rust covered 24.579 s, including a 5.000 s tail, with 60 frames, 29 mapped. Both captures had a 262,144-byte snap length, zero reported recorder/interface drops, zero truncated frames and zero decode errors. Both contained a DHCP release during cleanup. The advertised board window remained 5,760 bytes through FIN. Independent packet and device clocks were kept separate.

The separate #066 ledger contains exactly two reservations. It has no refund operation. The archived firmware source is `6380fae761b967934c200e7cce439e0a043ed769`. Both runs used host checkpoint `509db9c0cb6123d8bff315bd7e8ebbc3d2e18e36`. The archive SHA-256 is `31627943008d03fa4b5efefa12c28712bc477755840b79448980ebef344ba31e`. The runner checked archive members, image-embedded ELF hashes and accepted factory layout before installation. Both sanitized boot records matched their ELF. [Executed host-source hashes, artifact and receipt identities](../../experiments/arti-p4-network/review-066/manifest.json) · [Per-case SG64 rows and relative packet timelines](../../experiments/arti-p4-network/review-066/observations.json)

| Image | Application SHA-256 | ELF SHA-256 |
| --- | --- | --- |
| C/lwIP | `45b6aa31a8e8be9a41ce696440a4429e0aa69c2553524f24907ac678fee0bbb0` | `2668570c284505a48f62eac6db889007c34f0044650066d62d90d4eb50282ff6` |
| Rust | `e3202f685f53f701895ca79af643644906e8343e14b7a8ff75abdb9e65ae9d28` | `5a02312afa2720b505dd4e131f1ff0891a8abd23645666029025a263416ef366` |

Both read-only Hosted power-save queries returned 0 and enum 1 (`WIFI_PS_MIN_MODEM`). The version RPC returned −1 in both runs, so the installed C6 firmware version remains unknown. The campaign preserved the radio configuration, polling and deadlines. Power-save causation remains untested.

### Controls, recovery and follow-up

Four focused host tests passed before hardware use. They exercised occupied-port readiness failure and one accepted loopback echo, campaign order and duplicate reservations, a C image substituted into the Rust artifact directory, and a partial trace that preserved a positive checksum rejection. Preflight exposed an ICS address assignment delay, a 1 µs packet timestamp reversal, an empty idle capture, and a Windows PowerShell recorder exit-status issue. The committed setup waits for the preferred address, retains each sample and checks a real process exit. One host-originated subnet broadcast provided a known packet on the idle interface before diagnostic boot. No preflight consumed a board admission. [Focused controls](../../experiments/arti-p4-network/rxdiag/test_campaign.py)

Private COM8 checks verified the expected ESP32-P4 v1.3, 32 MB flash, accepted table and ordinary #049 recovery before installation. Only the factory application slot was written. After each case, readback verified #049, the table and all 262,144 Guard bytes. Both recovery boots reported the expected ELF, PASS and zero protected storage calls. Neither case entered quarantine. Windows verified hotspot Off and the prior settings on the original Ethernet upstream. The existing WLAN credential file retained its historical hash. The temporary credential file was removed. COM14, C6 firmware, eFuses and security configuration were untouched.

The experiment README's invalid separator byte was repaired as an encoding-only edit. The reviewed generator still inserts `RX_SDIO_STAGING` under the unbraced `if (s_running)`, leaving the following existing log/counter statement outside that condition. Both archived images retain that issue. Bracing the intended block, checking the generated fragment and auditing rebuilt images belong in a separate change.

**Smallest proposed follow-up:** one separately authorized C connection with the same `P` and timing, adding one observation between the host capture and the P4 hook. Prefer a read-only, tuple-matched C6 station receive observation after Wi-Fi decryption and before Hosted forwarding, if available. A positive event would place the remaining gap on the C6-to-P4 path. An absent event would narrow the gap only if that observer independently showed complete coverage. Verify that observation offline before requesting an admission. No further attempt is allocated here.

#062 cold-clock and identity-negative retain PASS. B remains FAIL at preparation, C remains NOT_STIMULATED, D remains FAIL and the five #062 ingress windows retain their scoped E verdicts. The two #066 capture verdicts apply only to their own recorded intervals. Both historical ledgers and the public-relay campaign remain closed.
