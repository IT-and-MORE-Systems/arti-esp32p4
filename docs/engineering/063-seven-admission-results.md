# Engineering Communication #063 — Seven-admission COM8 qualification

Cold-clock denial and identity-negative verification passed. Authenticated reconnect failed on the replacement leg. Both stress cases stopped before the stressed connection opened. **B and D failed. C was NOT_STIMULATED. E passed for all five #062 ingress windows.** All seven admissions were reserved and spent, five TCP openings were observed and corroborated, and zero admissions remain.

## Case results

| Case | Device (rc) / matched replay | Peer protocol | Recording | Association | Policy / prohibited | Reserved / observed TCP | Peer accepts / corroboration |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cold | PASS (0) / PASS | PASS | PASS | PASS | PASS / 0 | 0 / 0 | 0 / MATCH |
| identity | PASS (0) / PASS | PASS | PASS | PASS | PASS / 0 | 1 / 1 | 1 / MATCH |
| channel-loss | FAIL (39) / FAIL | FAIL | PASS | PASS | PASS / 0 | 2 / 2 | 2 / MATCH |
| held | FAIL (66) / FAIL | FAIL | PASS | PASS | PASS / 0 | 2 / 1 | 1 / MATCH |
| linger | FAIL (66) / FAIL | FAIL | PASS | PASS | PASS / 0 | 2 / 1 | 1 / MATCH |

Application acceptance requires both the matched device replay and the peer protocol. An opening is a unique fixture-directed TCP initiation. Retransmissions and repeated capture observations are counted once. A missing opening still consumes its reserved place. The peer corroboration column compares validated accepts with observed openings.

- **Cold.** The matched #055 device reported cold-clock denial and a genuine terminal PASS. The observer bound the sole tether client to the captured DHCP exchange and ARP on the hotspot interface. The recorded window qualified before the runner released any application reservation.
- **Identity negative.** The fixture validated the observed station, completed TLS and offered the Tor certificates. The board explicitly rejected the wrong expected identity, retired with zero owners and reported PASS. The peer observed closure before client NETINFO.
- **D — authenticated reconnect. FAIL.** The first leg authenticated and delivered NETINFO. The board reported station loss and retired to zero owners. Its cancellation call returned in 43.369 ms. The independent tether history qualified the departure, allowing the fixture to close the first socket. The station reconnected and the replacement TCP leg was accepted and validated. The peer then timed out before recording TLS completion. The board recorded 24,329.338 ms for the replacement TLS phase, followed by terminal 39 from channel negotiation. Neither a second certificate offer nor replacement NETINFO was observed. The evidence leaves the reason the peers failed to complete the replacement exchange unresolved.
- **B — software-held worker. FAIL at preparation.** TCP setup took 1,154.367 ms on the device. Preparation timed out with status 1 and the device returned 66. On the packet clock Windows emitted the preparation echo 0.094 ms after the request and later retransmitted it. The board's FIN still acknowledged relative sequence 1, short of the echo byte. The stress connection, cancellation, short retirement, heartbeat test and fresh measured exchange were never reached. The ingress trace establishes transmission at the host. It cannot locate the downstream delivery or read failure.
- **C — native wait. NOT_STIMULATED.** Device TCP setup took 1,534.373 ms. The peer emitted the preparation echo 0.257 ms after the request and later retransmitted it. The board closed without acknowledging the byte, reported preparation timeout and returned 66. The same-worker semaphore wait, deferred close, native close exit and measured echo ordering were never reached. The reviewed three-second positive-linger policy applies only to the stressed test socket.

## Capture and resource evidence

The Ethernet-connected Windows host shared its upstream through a session-only 2.4 GHz hotspot. The peer bound the numeric address discovered on the active Wi-Fi Direct virtual adapter. Npcap/dumpcap recorded unfiltered pcapng directly at that adapter before ICS translation or DNS proxy processing. The eight-second preflight sample contained 60 complete frames with a 262,144-byte snap length. The observer was armed before each test reset and association. Per-case receipts bind recorder creation and completed exit, paired wall and monotonic phase samples, the device terminal result, the observation tail, final peer events and contemporaneous station history. Raw captures, timestamps and identifiers are private.

| Case | Recorder life (s) | Tail (s) | Frames / station-mapped | Drops / truncated | Internal low (B) | PSRAM low (B) | DMA low (B) | Allocation failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold | 67.274 | 5.000 | 11 / 11 | 0 / 0 | 304796 | 31625344 | 265272 | 0 |
| identity | 78.591 | 5.000 | 75 / 46 | 0 / 0 | 249368 | 31595332 | 209844 | 0 |
| channel-loss | 123.321 | 5.000 | 228 / 79 | 0 / 0 | 247000 | 31586304 | 207476 | 0 |
| held | 73.083 | 5.000 | 34 / 28 | 0 / 0 | 352176 | 31588460 | 312652 | 0 |
| linger | 73.434 | 5.000 | 168 / 32 | 0 / 0 | 352496 | 31583724 | 312972 | 0 |

| Case | Max heartbeat gap (µs) | RX queue peaks (B) | TX queue peaks (B) | Retirement (µs) | Remaining owners |
| --- | --- | --- | --- | --- | --- |
| cold | — | — | — | — | — |
| identity | 35092 | 1987 | 241 | 19704 | 0 |
| channel-loss | 39962, 37064 | 1024, 768 | 536, 243 | 897, 9044 | 0, 0 |
| held | — | — | — | — | — |
| linger | — | — | — | — | — |

Memory lows and queue peaks are bytes. Multiple values follow device event order across both legs. A dash denotes an absent measurement. The sanitized receive-only UARTs preserve all emitted phase and allocation counters. Per-flow observations use only the capture clock. Device latency figures use only the device monotonic clock.

The four-second preparation deadline and 450 ms measured deadline cover different exchanges. In both stress cases the preparation byte was visible in both directions. The board retransmitted its request and Windows retransmitted the reply. The board never advanced its observed ACK beyond relative sequence 1. On the device, setup-end to preparation-end spanned 4,011.716 ms (held) and 4,011.712 ms (linger). Return 66 follows successful draining of the progress provider on this branch. Neither case emitted scheduled/actual cancellation, charged ownership, denied readmission, stress heartbeat, measured request/echo, or stress retirement timings. These quantities are unmeasured. The existing per-case reservations prohibit another attempt under #062.

## Execution and recovery

The [archived assignment](062-seven-admission-hardware.md) and runner were committed at `57673c2d581bcc80efd0f138d56f4b01b8eea07a` before the first device run. The separate #062 ledger used a campaign identity, an exclusive initialization and a seven-admission ceiling. A single transaction reserved each whole case with the existing 15-second backoff. The focused host suite passed 20 tests, including concurrent, duplicate, unallocated, overflow and historical read-only controls. The completed #058 ledger retained its original byte digest after the run.

The [evidence manifest](../../experiments/arti-p4-network/review-062/manifest.json) binds each case to its private receipt, capture, station history, peer record, UART and matched image. It lists the source revision, raw per-file SHA-256 values and LF/CRLF counts. The [executed source archive](../../experiments/arti-p4-network/review-062/executed-host-sources.zip) retains those exact checkout bytes.

| Installed profile | Application SHA-256 | ELF SHA-256 |
| --- | --- | --- |
| #055 channel | `7205513893f128789243d7b5bb11eb60978e54ac74305a3fec24dcb6a0e0af11` | `6266bc5d5d350a4a56a2dd6dc04df953871755dd2f6f412cc24c93290b3ab525` |
| #060 held | `aba38b79fbc535d471b78e4fe1dfe2daab47c408ea61bd6b21a15212c45d6aad` | `ffe9e0f7aec412ad769af0b3762c6e0a57f834faa5c7aaf44d5db624c1c6be8f` |
| #060 linger | `3b6eaddc171d58395d3a589dc5784ccacf31c426e2d6a8dffc4382aabc48b7f8` | `60a3636c7e0ba2a7c72d200e7eeb43d509b008be14499cb5fad438c6cbb58a91` |

The runner used the reviewed images and original timing bounds. Both archives and the installed profile members matched their manifests. The stress artifact check also verified resolved configuration, feature/profile selection, embedded ELF identity and dependency locks. All three profiles used sdkconfig SHA-256 `67bc94a148ea5e4c51ddd867992474ebe790de3ae973493274d98567ef54ae47`.

COM8 preflight matched the private board identity, ESP32-P4 revision v1.3, 32 MB flash, accepted table, ordinary #049 application and all 262,144 Guard bytes. All five recoveries verified the installed application, layout and Guard bytes. Each completed an ordinary stateless #049 boot with zero storage calls. Final application SHA-256 was `211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6` and boot ELF SHA-256 was `1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f`. Windows verified hotspot shutdown, prior access-point settings and the original Ethernet upstream. The firewall profile states and original WLAN credentials matched their preflight checks. The temporary credentials were removed. Both publication privacy scans passed. COM14, C6 firmware and security settings were untouched.

The public-relay campaign remains closed. #059 and #061 retain their original scope and verdicts.
