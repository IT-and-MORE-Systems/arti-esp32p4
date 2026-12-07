# Engineering Communication #059 — Controlled LAN hardware validation

COM8 passed identity, layout, ordinary #049 application and full Guard readback. The campaign stopped at the serving-AP capture prerequisite before installing a test image or provisioning the station. The private ledger has zero reservations. All six canonical admissions and four stress admissions remain available. The closed twelve-attempt public ledger received no new attempts. [Assignment #058](058-local-hardware-and-capture.md)

## Acceptance gates

| Gate | Verdict | Evidence and remaining limit |
| --- | --- | --- |
| A. Corrected canonical source on COM8 | INCONCLUSIVE | The #055 channel application, ELF, configuration and linked routing audit verified from the accepted archive. This campaign recorded no boot or execution of that image. |
| B. Software-held cancellation on COM8 | INCONCLUSIVE | The held profile built and passed its ELF audit. The host outer-caller regression returned status 33 with one worker charged. There is no device cancellation or retirement timing. |
| C. Actual native wait | NOT_STIMULATED | The separate linger image links the pinned lwIP deferred-close branch and semaphore-wait probe. No owned COM8 socket entered that wait during this campaign. |
| D. Controlled authenticated reconnect | INCONCLUSIVE | Loopback Arti verification and peer-side client NETINFO passed on replacement connections. Hardware station loss, reassociation and replacement authentication await a bounded board run. |
| E. Independent WLAN coverage | INCONCLUSIVE | The wired-host and gateway exports parsed. The gateway reported drops, and neither observation supplies the association's decrypted local-forwarding boundary. No board flow or serving association was captured. |

## Inventory and observation

The development computer had one connected physical Ethernet interface and disconnected Wi-Fi. Its selected wired interface held a preferred IPv4 address and its default gateway matched the authenticated Dream Machine SE. A numerical listen on that interface succeeded. The private inventory retains the interface, routes, controller mapping and bind result. The eventual board route is checked against the actual station before provisioning.

Read-only controller inventory identified UniFi OS **6.0.19**, Network **11.1.61** and an adopted **U7 Pro running 8.8.14.20179**. The WLAN from the existing credentials file matched one configured network. Its controller record had no explicit VLAN value. The serving BSSID, station address and VLAN at association time remain unverified. Neither the workstation nor gateway had an enrolled host-key entry for the inventoried AP. AP capture modes, duration limits and post-decryption visibility require the authenticated AP session.

| Private sample | Parsed export | Scope |
| --- | --- | --- |
| Wired development host | Ethernet pcapng, 769 frames, 3.008192 s, snap length 262,144, 765 frames with decoded IPv4, zero truncated frames, no interface capture-filter option | Wired endpoint sample. No board admission. |
| UDM-SE interface selected by its route to the host | Ethernet pcap, 77,750 frames, 3.902505 s, snap length 262,144, 77,749 frames with decoded IPv4, zero truncated frames, unfiltered tcpdump, 2,130 kernel drops | Gateway sample including its own management traffic. Drops make it unsuitable for complete coverage. |

The sample SHA-256 values are `1aa735d2754050297d479cacaed909b98cdbcc8df74ebf8af7c55f7d84a51e8c` for the wired host and `816a94c5f2f49c2d057b07a1285bd2e8902166a58643c0ebca55b4c9fa745f64` for the gateway. Both raw files and their inventories remain private. Any later traffic verdict applies only to observed traffic through the identified WLAN association during the bounded run. Shared-address observations cannot distinguish the P4 and C6.

## Host and build verification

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

## Recovery and handoff

The accepted procedure verified the expected COM8 P4 v1.3, 32 MiB flash, partition layout, installed #049 application and all 262,144 protected bytes against the private Guard reference. A second readback matched the private backup. A subsequent boot matched ELF `1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f`, reported zero storage calls and ended in PASS. The installed application is `211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6`. The initial system Python lacked the accepted esptool API. The pinned IDF Python completed the preflight and independent readback. This campaign performed zero flash writes.

**Access handoff.** Provide the existing authenticated Network/U7 Pro capture session, or an enrolled AP SSH alias with its verified host key, and the private station-to-AP mapping. The first AP export must establish which directions and forwarding paths are visible, whether IP is decoded, and the filter, length, drops and duration. The runner supports console export and SSH tcpdump, a pre-boot readiness barrier and a bounded tail. The existing private WLAN credentials, board authorization, Guard reference and recovery artifacts are available. [Private runner and capture procedure](../../experiments/arti-p4-network/README.md#controlled-lan-campaign-058)
