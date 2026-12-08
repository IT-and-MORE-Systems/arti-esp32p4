# Engineering Communication #075 — Infrastructure-WLAN echo without Windows Mobile Hotspot

**The one-byte echo succeeded on the infrastructure WLAN path.** The board ran the unchanged review-070 `ps-min` image with the C6 station in MIN_MODEM, the same image and mode that returned rc 72 over Windows Mobile Hotspot in #073. Here the board sent `P`, the peer's `P` reply reached the P4 consumer, and the board acknowledged it. The probe returned rc 0, the device terminal was PASS, and every receive stage from the first tuple-matched SDIO hook to the consumer was recorded for the reply byte. Worker retirement resolved, MIN_MODEM was set back and read back, and ordinary #049 recovery passed. The one authorized admission was used once, with no retry.

**This supports a difference associated with the hotspot path, or with that path's interaction with the station.** It does not single out ICS, the Windows driver or any other component, because the two paths differ in several ways at once (see *Path comparison and confounders*). It also does not exclude power saving in general. The supported #073 conclusion stands as it was: disabling power saving did not resolve the failure in that matched pair. [Assignment #074](074-infrastructure-wlan-echo.md) · [Matched power-save results, #073](073-matched-power-save-results.md) · [Hosted RPC lifetime, #071](071-hosted-rpc-lifetime-results.md)

| Dimension | #074 `infra-ps-min` (infrastructure WLAN) | #072 `ps-min` (hotspot), for reference |
| --- | --- | --- |
| Image identity | VERIFIED. One boot record of ELF `820884e0…`, before every policy event | VERIFIED, same ELF |
| Mode setup / probe attempted | VERIFIED. Original 1, setter 0, readback 1 / attempted | VERIFIED. Original 1, setter 0, readback 1 / attempted |
| Pre-close exchange (`rx68_exchange_rc`) | PASS, 0 | FAIL, 72 |
| Worker completion / retirement | `rx68_probe_rc` 0, retired 1 / RESOLVED | `rx68_probe_rc` 72, retired 1 / RESOLVED |
| C6 mode restoration | VERIFIED. Restore setter 0, readback rc 0, mode 1 | VERIFIED. Restore setter 0, readback rc 0, mode 1 |
| Device terminal | PASS, rc 0, alloc_fail 0, storage calls 0; equal to controller result | FAIL, rc 72, alloc_fail 0, storage calls 0; equal to controller result |
| Telemetry issues | none | none |
| Atomic reservations / board openings / validated peer accepts | 1 / 1 / 1 | 1 / 1 / 1 |
| Peer | Received `P`, submitted `P` (44 µs), observed EOF | Received `P`, submitted `P` (34 µs), observed EOF |
| Reply acknowledged by the board | yes, ACK 2 | no, ACK stayed at 1 |
| First confirmed P4 receive stage for the reply byte | SDIO byte (first tuple-matched hook) | none recorded |
| SG64 observation | COMPLETE, 35 records, 0 lost, nothing missing, no findings | GAP, 44 records, 0 lost, 17 byte requirements missing |
| Ordinary recovery | PASS. #049 ELF, zero protected storage calls | PASS. #049 ELF, zero protected storage calls |
| Capture | Peer-side Ethernet only, 18 frames, continuous, 0 drops | Pre-ICS host interface |

## Host-validation correction

Review of #073 found that the host accepted a device record that contradicted the firmware's own contract. A terminal `FAIL` with rc 0 was interpreted as MATCH with no issue, and the progression rule did not look at the telemetry issues list at all. Neither gap changed a #072 decision, because both #072 terminals were consistent, but either could have let a later run pass on an invalid record.

The firmware prints exactly one `storage_calls` event and then one result record. It reports `PASS` exactly when rc is 0, `alloc_fail` is 0 and the storage count is 0. Every other combination is `FAIL`. The telemetry interpreter now enforces that contract before it compares rc with the controller result:

- A deadline record, a missing rc or `alloc_fail`, or a status other than `PASS` or `FAIL` is an issue.
- A missing, duplicate or late protected storage count is an issue.
- A status that contradicts rc, `alloc_fail` and the storage count is an issue.
- A consistent `FAIL` caused by an allocation failure or a protected storage call is still reported as an issue.
- Only a consistent record can MATCH.

Progression now also requires an empty issues list, in addition to resolved retirement, verified restoration, PASS recovery and a matching terminal.

The controls feed both the raw firmware form and the runner's normalized form. They cover `FAIL` with rc 0, an invalid status, `PASS` with an allocation failure, a missing `alloc_fail`, missing, duplicate and late storage counts, and the valid `FAIL`/72 record, which still matches. A further control combines a matching terminal with a contradictory SG64 RX_RESULT: the terminal is MATCH, but the issue is reported and blocks progression. The telemetry suite has 9 tests, the #072 runner suite 8 and the #074 runner suite 6; all pass. [Interpreter](../../experiments/arti-p4-network/rxdiag/ps_telemetry.py) · [Telemetry controls](../../experiments/arti-p4-network/rxdiag/test_ps_telemetry.py) · [Progression controls](../../experiments/arti-p4-network/rxdiag/test_ps_campaign.py)

**Unchanged #072 replay.** Both private #072 transcripts and analyses were first checked against their digests in the review-072 manifest, and then replayed through the corrected interpreter. Every verdict is unchanged for both cases: image VERIFIED, setup VERIFIED, attempted, exchange FAIL, retirement RESOLVED, restoration VERIFIED and terminal MATCH. Each device record is `FAIL`/72 with `alloc_fail` 0 and storage count 0. Neither case has an issue, and the corrected rule still permits the `ps-min` progression that #072 recorded. The #072 ledger was not opened for writing and keeps its published hash. [Replay result](../../experiments/arti-p4-network/review-074/replay-072.json) · [Replay tool](../../experiments/arti-p4-network/rxdiag/ps_replay.py)

## Path comparison and confounders

Windows Mobile Hotspot stayed off for the whole assignment; no Wi-Fi Direct adapter was up when the runner checked before the case or afterwards. The board joined the infrastructure WLAN with the existing privately stored credentials, whose file and hash were preserved. The peer listened only on the PC's numeric Ethernet address.

Before the case, the runner checked that exactly one physical 802.3 adapter was up, carried the only default route and had a preferred IPv4 address. The private host inventory showed no VPN or tunnel route covering that subnet. The historical #058 inventory maps the WLAN to the LAN's default network without a VLAN, so the station and the peer share one subnet, bridged by the access point, with no router between them. The run confirmed this from the peer side:

- the accepted connection's source address lay inside the Ethernet subnet;
- its frames carried the board's station MAC on the wired segment;
- the peer validated that source before it read.

No client isolation was observed, but it was never configured or inspected, because the assignment excluded UniFi administration. **The serving access point, band and BSSID are UNVERIFIED.** The path is the infrastructure WLAN expected to be served by the U7 Pro; this report does not claim that a specific radio carried the frames.

The Windows Firewall was already disabled in every profile before #074 began, and no third-party firewall is registered. This assignment added no rule, changed no profile and left that state as it found it. This report does not establish the firewall state during the #072 hotspot runs. In those runs, however, the peer still received the request and submitted its reply, so inbound filtering on the host is not what lost the reply.

The two paths differ in more than the access point. Each difference below is a confounder that this single comparison cannot separate:

- **Access point and stack.** Windows Mobile Hotspot with ICS on the PC's own radio and driver, versus an infrastructure access point.
- **Addressing.** ICS DHCP and gateway, versus the LAN's DHCP and gateway.
- **Link parameters.** Security mode, band, channel, PHY rate and beacon/DTIM timing were not compared for either path.
- **Peer interface.** The hotspot peer answered over the hotspot's virtual interface. Here it answered over physical Ethernet, through the access point's bridge.
- **Capture point.** #072 captured on the pre-ICS host interface; #074 captured on the Ethernet interface. Neither observes the radio.
- **Radio environment and time.** Both #072 cases and the #074 case ran on 2026-12-08, about one hour apart according to the private transcript timestamps. The RF environment was not measured in either run and may have differed.
- **Sample size.** One case per path.

## Images and identities

The case used the corrected review-070 `ps-min` image, unchanged and unrebuilt. Before any serial access, the runner verified:

- the local archive hash, `0c405e53…`;
- the application and ELF digests against the review-070 manifest, including the ELF digest embedded in the application;
- generator revision `d8ea5c1`;
- requested mode 1;
- the factory layout.

| Profile | Requested mode | Application SHA-256 | ELF SHA-256 |
| --- | --- | --- | --- |
| `ps-min` | 1 (MIN_MODEM) | `d1b795663461bcf28e65f8fb0508d4c5cb78add1a02d64724795dae839196806` | `820884e0c5354e22c481e90035bce82d134cf3d3a1081b8e39a5e74d47790730` |

The image links the unchanged Rust archive `d8493cd6…`. The run used host checkpoint `f70e6996e23c32204d929dfb7bc67f4d70d64840`, and the runner refused uncommitted runner sources. The mode setter, its readback, the one `P` request and response and every deadline are unchanged from #072: setter 0, readback 1, combined exchange bound four seconds. [Manifest with executed host sources, evidence digests and ledger hashes](../../experiments/arti-p4-network/review-074/manifest.json) · [Runner](../../experiments/arti-p4-network/rxdiag/infra_campaign.py)

## Packet and stage timeline

Host packet times are milliseconds from the board's SYN. They are taken from the peer-side Ethernet capture, and every row is attributed by role only.

| Host packet event | ms |
| --- | ---: |
| Board SYN | 0.000 |
| Peer SYN-ACK | 0.164 |
| Board handshake ACK | 6.109 |
| Board `P` request | 6.291 |
| Peer `P` reply, ACK 2 | 7.579 |
| Board FIN, ACK 2 | 20.267 |
| Peer ACK 3 / peer FIN | 20.343 / 20.403 |
| Final board ACK 3 | 27.990 |

There was no repeated SYN, no retransmission and no RST. In #072, by contrast, the first SYN-ACK was lost and the SYN had to be repeated, both peer replies were lost, and the board never acknowledged the reply. Here the board acknowledged the reply in its FIN, which carried ACK 2. It sent no separate pure ACK before that.

**SG64.** Device times are microseconds from the diagnostic arm. Host and device clocks are not aligned, so only intervals within one column are comparable.

| P4 receive stage | Handshake SYN-ACK (µs) | Reply byte `P` (µs) |
| --- | ---: | ---: |
| First tuple-matched SDIO hook | 24,643 | 28,384 |
| Negotiated Hosted checksum mode | 24,646 | 28,386 |
| netif | 24,677 | 28,417 |
| pbuf / TCP/IP enqueue | 24,685 / 24,702 | 28,425 / 28,441 |
| TCP header / checksum / length | 24,712 / 24,715 / 24,717 | 28,449 / 28,451 / 28,452 |
| Active PCB, lwIP state | 24,723, SYN_SENT | 28,454, ESTABLISHED |
| In-window / accepted byte | — | 28,480 / 28,482 |
| Native read / consumer | — | 34,007 / 34,008 (1 byte each) |
| RX_RESULT | — | 38,932, rc 0 |

From the first SDIO hook to the accepted byte, the reply took 98 µs. It then waited 5.5 ms until the next native poll. The native receive summary recorded one would-block read before the positive read, and a maximum poll gap of 8.730 ms. No allocation failure, checksum rejection or window rejection was recorded. [Per-case SG64 rows, controller values and packet timeline](../../experiments/arti-p4-network/review-074/observations.json)

## Admission, preflight, restoration and recovery

The separate #074 ledger contains exactly one reservation, for `infra-ps-min`. It has no refund or retry operation, and its SHA-256 is `b73d5e99…`. The reservation was taken atomically immediately before the RAM-only provisioning frame, after the peer, the Ethernet recorder and the UART reader had been armed. The board opened one connection, and the peer accepted and validated one. The #058, #062, #066 and #072 ledgers kept their published hashes before and after the case. The public-relay campaign remains closed.

Preflight checks on COM8 confirmed:

- the expected ESP32-P4 revision v1.3, whose base MAC matched the identity record;
- 32 MB flash and the accepted partition table;
- the installed ordinary #049 application;
- all 262,144 Guard bytes, equal to the reference.

The Guard partition was privately backed up and checked. The #049 recovery application `211880ef…` and its ELF `1de91230…` were verified before use. A dry recorder test confirmed readiness, continuity and zero drops before the case.

Only the factory application slot was written. The bootloader, partition table and all other flash stayed unchanged. Readback verified the application and all Guard bytes after the write. After the case, the #049 application was restored. Readback verified it, the table and all 262,144 Guard bytes. The recovery boot reported the #049 ELF, PASS and zero protected storage calls. COM14, the C6 firmware, eFuses, Secure Boot and flash encryption were not touched. No UniFi controller, access point or SSH session was used.

The restore setter reported 0, and its readback reported rc 0 and mode 1, which equals the original mode. C6 restoration rests on that readback only, not on the successful P4 recovery boot.

**Capture coverage.** The capture ran on the Windows Ethernet interface with a filter limited to the board's station MAC. It was continuous, recorded 18 frames and dropped none; 9 of them belong to the TCP connection. **This is peer-side coverage only.** It cannot see traffic that the board sent to other destinations on the radio and never bridged to this segment, and the #073 hotspot coverage PASS does not carry over to it. This report therefore makes no whole-device no-leak claim. Raw captures, full UART logs, private manifests, peer records, addresses and backups remain private. No WLAN credential or identifying network value appears in this report or in the published review files.

## Addendum — handshake comparison across published timelines

This addendum was added after the first #075 commit. It uses only published timelines, with no board access, no admission and no rebuild:

- the four #062 flows in [review-064/flows.json](../../experiments/arti-p4-network/review-064/flows.json);
- the two #066 flows in [review-066](../../experiments/arti-p4-network/review-066/observations.json);
- the two #072 flows in [review-072](../../experiments/arti-p4-network/review-072/observations.json);
- the #074 flow in [review-074](../../experiments/arti-p4-network/review-074/observations.json).

Every value below was recomputed from those files.

**Every hotspot flow needed a repeated SYN-ACK.** In all eight hotspot flows, the peer answered the board's SYN within 0.2 ms and then sent the SYN-ACK a second time about one second later. The board sent its handshake ACK only after that repeat, 1,006.256 to 1,168.483 ms after its first SYN. In three flows, the board also repeated its own SYN before the second SYN-ACK arrived. The #074 infrastructure flow completed its handshake in 6.109 ms, with one SYN-ACK and no retransmission of any segment.

Times are milliseconds from the board's first SYN, on the host capture clock.

| Flow | Path | Peer SYN-ACKs | Repeated board SYN | Board handshake ACK |
| --- | --- | --- | ---: | ---: |
| #062 B, held | hotspot | 0.089, 1,010.167 | — | 1,147.802 |
| #062 C, linger | hotspot | 0.106, 1,003.949 | 730.559 | 1,018.597 |
| #062 D, original leg | hotspot | 0.088, 1,004.238 | — | 1,014.855 |
| #062 D, replacement leg | hotspot | 0.070, 1,015.223 | — | 1,168.483 |
| #066 C/lwIP | hotspot | 0.120, 1,013.223 | — | 1,031.366 |
| #066 Rust | hotspot | 0.173, 1,006.318 | — | 1,012.324 |
| #072 `ps-min` | hotspot | 0.104, 1,003.107 | 861.818 | 1,008.101 |
| #072 `ps-none` | hotspot | 0.104, 1,001.646 | 548.287 | 1,006.256 |
| #074 `infra-ps-min` | infrastructure WLAN | 0.164 | — | 6.109 |

**On the hotspot path, the symptom therefore starts at the handshake, before the one-byte reply exists.** The missing reply in #066 and #072 is a later instance of the same pattern, in which the board did not act on a segment that the peer had sent.

### Peer-to-board segments at the SDIO hook

The four hotspot runs with SG64 instrumentation are #066 C/lwIP, #066 Rust, #072 `ps-min` and #072 `ps-none`. For these runs, the table lists each peer-to-board segment up to the board's FIN. It shows whether a matching record appeared at the first tuple-matched Hosted/SDIO hook.

That hook records each frame's payload length and its sequence offset from the first SYN-ACK it saw. It does not record TCP flags. All four recordings lost no records. None of them contains any record with a payload at that hook.

| Peer segment, in host order | C/lwIP | Rust | `ps-min` | `ps-none` | Basis of the match |
| --- | --- | --- | --- | --- | --- |
| 1. First SYN-ACK | not seen | not seen | not seen | not seen | Inferred, see row 2 |
| 2. Repeated SYN-ACK | seen | seen | seen | seen | **Inferred from timing.** Both SYN-ACKs have identical content |
| 3. `P` reply (offset 1, 1 byte) | not seen | not seen | not seen | not seen | Content. No 1-byte record exists |
| 4. Peer pure ACK (offset 2, 0 bytes) | seen | seen | seen | seen | Content and PCB state ESTABLISHED |
| 5. `P` retransmission (offset 1, 1 byte) | not seen | not seen | not seen | not seen | Content. No 1-byte record exists |

The two SYN-ACKs cannot be told apart by content, so rows 1 and 2 rest on timing. The device recorded its SYN-ACK and its pure ACK this far apart, in ms:

| Run | Device interval | Host interval from repeated SYN-ACK | Host interval from first SYN-ACK |
| --- | ---: | ---: | ---: |
| C/lwIP | 1,113.296 | 1,114.042 | 2,127.145 |
| Rust | 1,121.253 | 1,121.511 | 2,127.656 |
| `ps-min` | 1,354.155 | 1,354.986 | 2,357.989 |
| `ps-none` | 1,047.670 | 1,045.969 | 2,047.511 |

The device intervals agree with the repeated SYN-ACK to within 1.7 ms, and they differ from the first by about a second. This is consistent with the board's own behaviour: it sent no handshake ACK until after the repeat.

Up to the board's FIN, the order in all four runs is therefore missed, seen, missed, seen, missed. **This is an observation, not a cause.** The frames that were not seen include both handshake and data segments, and both first transmissions and retransmissions. The data does not show where those frames were lost.

After the board's FIN, the peer sent an ACK and a FIN, 73 to 86 µs apart on the host. C/lwIP and `ps-min` each recorded one 0-byte segment in FIN_WAIT_1, and the timing cannot resolve which of the two it was. Rust and `ps-none` recorded neither.

The single #074 run also had an SG64 recording, but on the infrastructure path. It saw the only SYN-ACK and the `P` reply at the same hook. Its recording ended at the probe result, before the close.

### Limits and historical verdicts

- The infrastructure side of this comparison is one run.
- The serving access point, band and BSSID of that run are unverified.
- Its capture is peer-side Ethernet only.
- Nothing here names Windows, ICS, the AX210 driver or the C6 as the proven cause.

[Report #053](053-network-channel-results.md) already recorded replacement-connection timeouts before any hotspot campaign. On the then-existing WLAN, both replacement connections after a deliberate station loss reached their transmitted VERSIONS cell and timed out before the peer's VERSIONS response. Windows Mobile Hotspot was introduced only later, in #058. The #062 D failure may therefore have a cause independent of the hotspot handshake pattern, even though its two legs also show that pattern. B, C and D keep their historical verdicts: B remains FAIL at preparation, C remains NOT_STIMULATED and D remains FAIL.

## Conclusion and limits

On the infrastructure WLAN path, with the same `ps-min` image and MIN_MODEM, the missing-reply symptom from #067 and #072 did not occur. The reply reached every P4 receive stage, and the probe completed with rc 0.

**What this supports:** the missing reply is associated with the Windows Mobile Hotspot path, or with that path's interaction with the station. MIN_MODEM by itself is not sufficient to produce it.

On the hotspot path the symptom already starts at the TCP handshake: all eight published hotspot flows needed a repeated SYN-ACK, while the infrastructure flow completed in about 6 ms (see the addendum above).

**What it does not show:**

- It does not uniquely prove an ICS, Windows driver or Windows radio defect; the confounders above remain.
- It does not exclude power saving in general. #073 showed only that disabling it did not resolve the failure in that matched pair. This case showed that MIN_MODEM did not prevent success on another path.
- It does not establish a reproducible success rate from one connection.
- It does not claim whole-device coverage.

The next useful separation would change one hotspot-side factor at a time, for example band or security mode, or capture at the radio. Each would need its own admission.
