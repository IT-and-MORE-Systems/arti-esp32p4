# Engineering Communication #059 — Controlled LAN hardware validation

## Windows Mobile Hotspot campaign

The Windows host served an ephemeral 2.4 GHz WPA2 network to the Waveshare C6 over the Intel Wi-Fi 6E AX210 160MHz, driver 23.150.0.4. The WinRT tethering API reported the Ethernet Internet profile eligible and the selected band supported. Windows retained its Realtek Ethernet upstream during the run. The peer bound the discovered numerical IPv4 address on the single active Wi-Fi Direct virtual adapter. The hotspot shared the upstream connection. Credentials for this session went to COM8 through the existing CRC-protected RAM-only path after the matched boot and remote RAM-storage acknowledgement.

### Acceptance gates

| Gate | Verdict | COM8 evidence |
| --- | --- | --- |
| A. Corrected canonical source execution | PASS | Five cases booted the matched #055 channel ELF. Cold denial, positive authentication and pending-loss replacement passed ordered replay. The other two cases failed as recorded below. |
| B. Software-held ownership | FAIL | ABI return took 0.249 ms from cancellation with one worker charged. The short wait preserved ownership, readmission was denied, heartbeat advanced and retirement completed. The unrelated socket echo missed its window. |
| C. Actual native wait and responsiveness | FAIL | The owned blocking-close socket entered the pinned native semaphore wait with deferred close and outstanding data under three-second positive linger. Close returned zero. The unrelated socket echo missed its window. |
| D. Controlled authenticated reconnect | FAIL | The pending-loss replacement authenticated and delivered NETINFO. After loss of an already authenticated session, the replacement reached TCP and timed out in TLS. |
| E. Independent WLAN ingress coverage | INCONCLUSIVE | Four case windows qualified at hotspot ingress. Three lacked a required receipt binding or complete observer-to-peer corroboration. |

### What the observer measured

Pktmon returned access denied for status and component enumeration under the development account. The campaign used the existing Npcap driver and dumpcap 4.6.5 on the Wi-Fi Direct virtual adapter. Npcap produced original pcapng files directly. The private evidence includes adapter and binding inventories, capture settings, drop counters, the files and the WinRT tether-client history. A four-second qualification sample contained five complete Ethernet frames with a 262,144-byte snap length. Each case then armed its own unfiltered recorder before COM8 installation and boot, ran through terminal completion and kept a five-second tail.

The control PC saw board frames with their original source MAC, decoded IP and both tagged and untagged Ethernet headers. The DHCP ACK, ARP exchange and WinRT association identified the station at the hotspot interface before ICS translation or DNS proxy processing. Flow analysis used name resolution disabled, deduplicated SYNs by original source address, source port and initial sequence, and retained every captured frame for classification. DHCP RELEASE was counted only when the client MAC, leased source, client-address field, destination and server identifier matched. A query to Windows would count as board DNS. Scope covers the observed association at Windows' Wi-Fi Direct data interface. Radio management frames, other interfaces and per-chip attribution are outside that observation.

| Case | Reserved / observed TCP | Frames / station-mapped | Capture ready through tail (s) | Device and peer | Ingress verdict |
| --- | ---: | ---: | ---: | --- | --- |
| Cold clock | 0 / 0 | 159 / 15 | 68.981 | PASS | INCONCLUSIVE. The original receipt lacks the contemporaneous tether-history digest. |
| Positive | 1 / 1 | 52 / 50 | 79.471 | PASS | PASS |
| Identity negative | 1 / 1 | 159 / 31 | 73.297 | FAIL | INCONCLUSIVE. The observed lease differs from the frozen station address. |
| Pending loss | 2 / 2 | 138 / 89 | 98.469 | PASS | PASS |
| Authenticated loss | 2 / 2 | 228 / 76 | 130.499 | FAIL | INCONCLUSIVE. The peer accepted only the first of the two observed TCP openings. |
| Software hold | 2 / 2 | 43 / 40 | 74.316 | FAIL | PASS |
| Positive linger | 2 / 2 | 180 / 48 | 73.435 | FAIL | PASS |

All seven exports parsed, with 959 frames, 349 station-mapped frames, ten unique TCP openings, zero reported capture losses and zero truncated frames. Each mapped TCP opening had a handshake reply. The detector found no unexpected outbound application flow among the mapped frames. The case-specific limits above apply to that observation. The private evidence includes a separate hash for each raw pcapng; the public manifest also records each export's first-to-last-packet duration.

The identity-negative reservation reached TCP, then the fixture rejected the station's changed DHCP address before offering a Tor certificate. The board returned 36. For subsequent cases the manifest pinned the station MAC and the exact local endpoint. The fixture checked the accepted address against the Windows route and neighbor table on the hotspot adapter, then used it in NETINFO. The ledger retained the failed reservation.

During pending loss the cancelled caller returned in 27.681 ms. The two retirements took 0.810 ms and 19.377 ms and each ended with zero owned workers. The replacement verified the Tor certificates and sent NETINFO. During authenticated loss the first leg verified and sent NETINFO, the caller returned in 27.914 ms and both retirements ended with zero owned workers. The observer saw the second TCP handshake. The fixture was still waiting for the first socket to report closure when replacement TLS timed out. The board returned 33. A subsequent fixture change closes its owned first socket after both a device loss report and an observed Windows station departure. A loopback control kept the first TCP connection open and exercised that path successfully. The hardware result above belongs to the original run.

### Hardware cancellation measurements

All times below are milliseconds on the device monotonic clock. The software profile deliberately held worker ownership. The native profile used blocking close with three-second positive linger on its owned test socket, accepted 5,760 bytes for native transmission, recorded the deferred close, entered the native wait and exited close with status zero. This evidence applies to that test policy. The canonical provider used its ordinary teardown.

| Test profile | Scheduled to ABI return | Actual call to ABI return | Actual call to release or close exit | Release or close exit to retirement acknowledgement | Heartbeat ticks during short wait |
| --- | ---: | ---: | ---: | ---: | ---: |
| Software hold | 4.247 | 0.249 | 860.001 | 2,322.319 | 3 |
| Positive linger | 4.979 | 0.372 | 3,190.137 | 39.817 | 2 |

Both profiles returned with one worker charged, returned 34 on the short retirement wait, denied diagnostic readmission and ended with zero owned workers. Both recorded zero for unrelated I/O progress and terminal result 64. The peer accepted both TCP connections in each case. The required one-byte echo exchange did not complete inside the profile's 450 ms connect-and-echo window.

### Verification and recovery

All seven cases used the existing ledger and spent exactly ten local application admissions with no repeats. The closed public ledger remained at twelve. Each case restored ordinary stateless #049 and independently verified the application, layout and all 262,144 protected Guard bytes. The final boot matched ELF `1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f`, recorded zero storage calls and passed. The installed application SHA-256 is `211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6`.

The session-only hotspot was stopped after recovery. Windows reported it off, the saved prior access-point settings matched, the original Ethernet profile was still selected and the firewall profile states matched their snapshot. The campaign required no firewall exception or UniFi access. Raw captures, station mappings and unredacted inventories remain in the private campaign directory. Any further COM8 application admission requires a separate allocation.

The host checks passed 15 Rust network and channel tests, six upstream certificate tests and 12 local control groups. These controls cover tagged and duplicate frames, changed leases, a wrong neighbor or interface, board DNS addressed to Windows, DHCP RELEASE validation, and reconnection with a silent first socket. Historical offline verification reproduced 13 prior outcomes and rejected 72 negative controls. The corrected channel and both stress images retain their previously verified application, configuration and ELF identities. The [hotspot evidence manifest](../../experiments/arti-p4-network/review-058-hotspot/manifest.json) records the artifact and capture digests, allowlisted peer events, UART hashes, counters, timed capture windows, receiver verdicts and recovery boots. The adjacent UART files contain the sanitized receive direction only.

## Initial UniFi preflight � historical record

The original handoff and results follow for provenance. The hotspot addendum superseded the AP access prerequisite.


COM8 passed identity, layout, ordinary #049 application and full Guard readback. The campaign stopped at the serving-AP capture prerequisite before installing a test image or provisioning the station. The private ledger has zero reservations. All six canonical admissions and four stress admissions remain available. The closed twelve-attempt public ledger received no new attempts. [Assignment #058](058-local-hardware-and-capture.md)

### Acceptance gates

| Gate | Verdict | Evidence and remaining limit |
| --- | --- | --- |
| A. Corrected canonical source on COM8 | INCONCLUSIVE | The #055 channel application, ELF, configuration and linked routing audit verified from the accepted archive. This campaign recorded no boot or execution of that image. |
| B. Software-held cancellation on COM8 | INCONCLUSIVE | The held profile built and passed its ELF audit. The host outer-caller regression returned status 33 with one worker charged. There is no device cancellation or retirement timing. |
| C. Actual native wait | NOT_STIMULATED | The separate linger image links the pinned lwIP deferred-close branch and semaphore-wait probe. No owned COM8 socket entered that wait during this campaign. |
| D. Controlled authenticated reconnect | INCONCLUSIVE | Loopback Arti verification and peer-side client NETINFO passed on replacement connections. Hardware station loss, reassociation and replacement authentication await a bounded board run. |
| E. Independent WLAN coverage | INCONCLUSIVE | The wired-host and gateway exports parsed. The gateway reported drops, and neither observation supplies the association's decrypted local-forwarding boundary. No board flow or serving association was captured. |

### Inventory and observation

The development computer had one connected physical Ethernet interface and disconnected Wi-Fi. Its selected wired interface held a preferred IPv4 address and its default gateway matched the authenticated Dream Machine SE. A numerical listen on that interface succeeded. The private inventory retains the interface, routes, controller mapping and bind result. The eventual board route is checked against the actual station before provisioning.

Read-only controller inventory identified UniFi OS **6.0.19**, Network **11.1.61** and an adopted **U7 Pro running 8.8.14.20179**. The WLAN from the existing credentials file matched one configured network. Its controller record had no explicit VLAN value. The serving BSSID, station address and VLAN at association time remain unverified. Neither the workstation nor gateway had an enrolled host-key entry for the inventoried AP. AP capture modes, duration limits and post-decryption visibility require the authenticated AP session.

| Private sample | Parsed export | Scope |
| --- | --- | --- |
| Wired development host | Ethernet pcapng, 769 frames, 3.008192 s, snap length 262,144, 765 frames with decoded IPv4, zero truncated frames, no interface capture-filter option | Wired endpoint sample. No board admission. |
| UDM-SE interface selected by its route to the host | Ethernet pcap, 77,750 frames, 3.902505 s, snap length 262,144, 77,749 frames with decoded IPv4, zero truncated frames, unfiltered tcpdump, 2,130 kernel drops | Gateway sample including its own management traffic. Drops make it unsuitable for complete coverage. |

The sample SHA-256 values are `1aa735d2754050297d479cacaed909b98cdbcc8df74ebf8af7c55f7d84a51e8c` for the wired host and `816a94c5f2f49c2d057b07a1285bd2e8902166a58643c0ebca55b4c9fa745f64` for the gateway. Both raw files and their inventories remain private. Any later traffic verdict applies only to observed traffic through the identified WLAN association during the bounded run. Shared-address observations cannot distinguish the P4 and C6.

### Host and build verification

| Check | Result |
| --- | --- |
| Pinned Rust host suite | 15 network, socket, TLS and channel tests passed. The channel test exercised positive verification, identity rejection, two consecutive authenticated sessions and cold admission. Six additional upstream certificate tests passed. |
| Host outer caller | Scheduled-to-return 0.4955 ms and call-to-return 0.0512 ms with one worker live. Software hold 850.5307 ms, three heartbeat ticks during the short wait, unrelated socket progress 6.1504 ms, retirement after release 36.4152 ms. |
| Private peer and detector controls | Loopback EOF before VERSIONS followed by second accept, atomic two-leg accounting, route input rejection, UART CRC, synthetic pcap/pcapng import, SYN retransmission deduplication, unexpected traffic, missing coverage, truncation, hidden-filter and binding controls passed. Synthetic stress UART controls accepted ordered measurements against both matched binaries and rejected late return, lost ownership, missing heartbeat and late unrelated I/O. Synthetic controls supply host evidence only. |
| Historical evidence | Original matched replays and negative controls passed the existing offline verifier. The #055 bundle independently verified all three accepted profiles. |
| Stress build provenance | Two independent preparations produced the same 2,595-file SHA-256 tree `9139554cc09e5236bd6173e07b558637f06e53ecde7e9b73ee49d35c4fd00e10`. Both resolved configurations, component locks, ELF routing audits and matched archive checks passed. |

The ordinary cases use the accepted #055 image directly. The stress bundle identifies the source, dependencies, effective CMake profile, Rust feature, sdkconfig, layout, factory image and matched ELF for each profile. [Canonical #055 manifest](../../experiments/arti-p4-network/review-055/manifest.json) · [Stress manifest](../../experiments/arti-p4-network/local-artifacts.json) · [Matched stress images](../../experiments/arti-p4-network/local-targets.zip)

| Profile | Application SHA-256 | ELF SHA-256 |
| --- | --- | --- |
| Canonical channel | `7205513893f128789243d7b5bb11eb60978e54ac74305a3fec24dcb6a0e0af11` | `6266bc5d5d350a4a56a2dd6dc04df953871755dd2f6f412cc24c93290b3ab525` |
| Software hold | `5c8fe76a6b14e8730f7d9c560658cc3f3d043113de63a5db9857efa4981c8657` | `e7c56dba04480156d1fa4849fb732cb984a5edf8b83c1dab5cbd8a046201760d` |
| Native linger | `69d5015aa575d3c0fd2b891a8be929a8fd81c2c303694d7455facab2721e4512` | `3df27fcb5819a92f3a6d322d58204678b98432bf0ae61b22f0920dfd0b91d7ee` |

The software profile holds a connected worker while the caller receives cancellation and checks the occupied pool. The native profile sets a three-second positive linger on its owned socket, supplies up to 96 KiB over at most 250 ms, and switches that socket to blocking close. The peer holds a small receive window and pauses its reads while an unrelated connection echoes one byte. Cancellation is scheduled only after the worker enters the real semaphore-wait path and the pinned TCP/IP thread defers the same local port's close with unsent or unacknowledged data. The profile checks close exit and the device-monotonic caller, progress, release and retirement measurements. The canonical provider retains its normal nonblocking/default-linger teardown. A successful stress run would apply to the deliberate linger policy.

The controlled protocol fixture verifies the Tor link against ephemeral test identities. Consensus membership, the earlier public-relay VERSIONS timeouts, transport READY and production security remain outside this evidence.

### Recovery and handoff

The accepted procedure verified the expected COM8 P4 v1.3, 32 MiB flash, partition layout, installed #049 application and all 262,144 protected bytes against the private Guard reference. A second readback matched the private backup. A subsequent boot matched ELF `1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f`, reported zero storage calls and ended in PASS. The installed application is `211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6`. The initial system Python lacked the accepted esptool API. The pinned IDF Python completed the preflight and independent readback. This campaign performed zero flash writes.

**Access handoff.** Provide the existing authenticated Network/U7 Pro capture session, or an enrolled AP SSH alias with its verified host key, and the private station-to-AP mapping. The first AP export must establish which directions and forwarding paths are visible, whether IP is decoded, and the filter, length, drops and duration. The runner supports console export and SSH tcpdump, a pre-boot readiness barrier and a bounded tail. The existing private WLAN credentials, board authorization, Guard reference and recovery artifacts are available. [Private runner and capture procedure](../../experiments/arti-p4-network/README.md#controlled-lan-campaign-058)
