# Waveshare P4 network and Tor channel laboratory

The P4 owns the IPv4 stack, application sockets, clock and TLS entropy. The installed C6 supplies the station radio over four-bit SDIO. This one-shot diagnostic accepts a numerical endpoint and two expected identities from a private, frozen upstream manifest. [Measured results and unresolved checks](../../docs/engineering/053-network-channel-results.md)

## Build and host fixtures

Use the #049 verified source tree, IDF 6.1.1 at `051e4c4eb20346e043cdd47bc388fde75ff8af63`, Espressif GCC 15.2.0, Rust nightly-2026-10-19 with rust-src, and the project's Cargo registry cache. Run these commands in the IDF PowerShell from this directory. The clean destination must be a sibling of the accepted source tree. With long Windows paths, use a short local build path. Python needs OpenSSL on PATH and the cryptography package for the loopback fixtures.

```powershell
python -B prepare.py D:/p48 D:/network-lab
python -B source_digest.py D:/network-lab
./build.ps1 D:/network-lab underlay
./build.ps1 D:/network-lab channel
./build.ps1 D:/network-lab fault
python -B test_host.py D:/network-lab
Push-Location D:/network-lab
cargo +nightly-2026-10-19 test --locked -p tor-proto --lib channel::handshake::test::certs
Pop-Location
python -B verify_evidence.py
```

Preparation checks all 2,188 accepted #049 inputs, applies the Arti and native-owner patch, installs the checksum-pinned ring archive and overlays the network diagnostic. The build driver checks the resolved component lock and Kconfig, then audits the linked ELF. The host runner generates ephemeral peer keys, serves loopback TLS and Tor handshakes, and checks server-side receipt of the client's NETINFO. The archive validator can run offline using Python's standard library.

## COM8 procedure

The private reference and identity paths belong to the hardware operator. `board.py backup` requires the known #049 application, the original flash layout and the matching 256 KiB Guard contents. `install` verifies the current image and target layout and writes the factory application. `recover` reinstalls #049. `verify` independently reads back the application, layout and complete Guard partition. The matched directories use the filenames in the evidence ZIPs. See each driver's `--help` for arguments and [the handoff](../../HARDWARE.md).

For an authorized new campaign, `provision.py LAB PRIVATE_MANIFEST freeze INDICES...` creates the immutable target selection from the pinned Arti source. The indices, their order, and all endpoint tuples stay private. The `run` action takes a private credentials **path**, a matched ELF and a new sanitized capture path. The file contains UTF-8 JSON string fields `ssid` and `password`. After the boot identity and the remote volatile-storage acknowledgement, the runner sends one CRC-checked 173-byte UART record. The selected case controls the diagnostic and the host supplies current UTC. Keep the manifest and its SQLite attempt ledger together. For this campaign the ledger is closed at 12 admissions. Offline replay needs neither private input.

The positive case runs upstream channel negotiation, verifies both Tor identities and the TLS peer certificate, starts the channel reactor and terminates it. The identity case flips one expected Ed25519 bit locally. Cold mode leaves UTC unavailable. Pending-loss and channel-loss request local STA disconnect, confirm the callback and RPC reply, back off for 15 seconds and admit a second operation on the new station generation. The fault image requests ring randomness after a successful key exchange with the hardware entropy fault armed. The deliberate halt requires recovery through the board procedure.

## Evidence

Each measured ZIP contains the factory application, ELF, linker map, sections, resolved configuration, disassembly audit, bootloader, partition table and flash argument record. The board procedure writes only the factory slot. The manifest binds the captures to the exact binaries. Public UART records contain only allowlisted phase names, integers, opaque task identifiers and ELF hashes. The public evidence excludes UART TX, raw wireless captures and the private endpoint list. The independently observed wire result is pending.

The review-builds ZIP contains the three canonical review profiles under the channel, underlay and fault directories. The review cold-clock capture belongs to that channel ELF. The historical measured ZIPs preserve the identities of the earlier public-relay runs.

## PR #7 review follow-up

The board caller receives the logical result from `network_diagnostic` and owns a separate retirement handle. Before admitting the next diagnostic or releasing the station, it acknowledges physical completion with `network_retire`. A timeout preserves the handle and the socket worker's capacity charge. The one-shot station owner reports the missed deadline and continues waiting with Hosted and the netif live.

Offline replay uses the matched factory image to select its trace schema, including the DMA and per-task stack records. The ordered phase checks apply to ordinary runs, recorded failures, reconnect timeouts and the deliberate entropy stop. [Review results, commands and build evidence](../../docs/engineering/055-pr7-review-results.md)

## Controlled LAN campaign #058

The instructions below document the completed #058 campaign. Its ten reservations are spent. [Offline review #061](../../docs/engineering/061-pr8-review-results.md) identifies the proposed seven-admission follow-up and the separately built stress profiles. The candidate runner checks ordinary cases against canonical #055 and stress execution against `review-060/artifacts.json`. Historical capture analysis selects the artifact manifest bound to that run.

The #060 stress peer first validates a preparation echo on the unrelated stream. It keeps that stream open for the measured exchange during ownership of the second connection. The Windows receipt now includes OS recorder lifetime, paired monotonic and wall-clock measurements, device-terminal evidence and the digest of the final peer record. Historic SSH or console receipts without a comparable clock binding yield inconclusive recording coverage.

For offline reproduction, run `python -B review-060/reanalyze.py PRIVATE_058 OUTPUT` and `python -B local_artifacts.py --candidate-060` from the experiment directory. The former reads the prior immutable evidence and writes sanitized summaries to the supplied output directory.


### Receive diagnosis (#064)

Both isolated profiles are prepared for offline review. The [#065 report](../../docs/engineering/065-tcp-receive-diagnosis-results.md) links the matched images, generated sources, resource measurements and packet timelines. To reproduce the target builds on the pinned Windows toolchain, start with a fresh #052 workspace from the accepted #049 base. Copy the already verified Hosted managed component from an accepted build into the new project's `managed_components` directory. Run from this experiment directory in the configured IDF/Rust environment.

```powershell
python -B prepare.py $Accepted049 $FreshLab
Copy-Item -Recurse "$AcceptedBuild/p4-image/managed_components" "$FreshLab/p4-image/managed_components"
python -B rxdiag/prepare.py $FreshLab $env:IDF_PATH
./build.ps1 $FreshLab rx-c
./build.ps1 $FreshLab rx-rust
```

The source generator checks the input files before instrumenting private copies. The CMake profile selects those copies only in the two receive builds. The Rust instrumentation lives in the isolated lab behind `rx-rust`. For offline capture replay use `python -B review-064/trace.py PRIVATE_062 OUTPUT_JSON`. The two closed hardware ledgers have no receive-probe cases.

### Seven-admission COM8 qualification (#062)

The current runner uses the separate #062 private directory and `062.sqlite`. Initialization creates the ledger exclusively. The immutable allocation allows cold (0), identity (1), channel-loss (2), held (2) and linger (2), each once. The runner qualifies the zero-admission cold capture and application replay before releasing the application cases. Case reservations use a single transaction and remain spent through interruption or failure. The #058 ledger is available to historical analysis in read-only mode.

The three canonical cases use the verified #055 channel profile. Both stress cases use the matching profiles from `review-060/targets.zip`. [Assignment #062](../../docs/engineering/062-seven-admission-hardware.md) · [Qualification results](../../docs/engineering/063-seven-admission-results.md)

### Historical #058 procedure

The following procedure describes the completed #058 campaign at its original revision.

Use the verified #055 `channel/` directory from `review-055/targets.zip` for the five ordinary cases. Extract `held/` and `linger/` from `local-targets.zip` into separate private matched directories for the two stress cases. The local driver checks the factory application, embedded ELF identity, ELF file and configuration before opening COM8. Use the IDF 6.1 Python with pyserial, esptool and cryptography, and make OpenSSL available on PATH.

Keep a single private campaign directory outside Git. `local_campaign.py PRIVATE init` creates its SQLite ledger exclusively. The current lab already has this ledger and its verified Guard backup. Reuse it. Each invocation reserves its whole case before installation, including both reconnect legs, and consumes the reservation on failure. Cold reserves its case once at zero cost. The C6 stays on WLAN. The numerical peer uses the selected host address, an ephemeral port and the observed station address. Both reconnect legs share the signed certificates. The same Windows on-link route must still select that interface when sending the UART frame.

### Windows Mobile Hotspot addendum

Use Windows PowerShell 5.1 for the tethering APIs. Keep using the existing ledger in `PRIVATE`. Create a user-restricted `PRIVATE/hotspot` directory outside Git. The session runner creates fresh credentials there when `temporary.json` is absent, snapshots the prior configuration under Windows user encryption, and starts a session-only WPA2 network on the active Ethernet Internet profile. Check the Wi-Fi driver's version, tethering capability and the 2.4 GHz band before proceeding.

```text
powershell.exe -NoProfile -File hotspot.ps1 start PRIVATE/hotspot
powershell.exe -NoProfile -File hotspot.ps1 inventory PRIVATE/hotspot
```

Record the active Wi-Fi Direct virtual adapter from `Get-NetAdapter -IncludeHidden`, its preferred IPv4 address and prefix from `Get-NetIPAddress`, and the corresponding capture component. Check Pktmon status and local help without modifying an existing session. The measured path uses Npcap with the adapter GUID from `dumpcap -D`. Save an unfiltered full-snap-length sample on that GUID and retain adapter inventory, settings, stderr counters and the original pcapng privately. The Wi-Fi Direct interface carries both VLAN-tagged and untagged frames. The scope is the hotspot ingress data path before ICS translation and DNS proxy handling. Internet sharing may be active.

For the cold case set `capture_mode` to `hotspot`, `boundary` to `windows-hotspot-pre-ics`, `board` and `station_mac` to JSON null. Set `host`, `interface_index`, `interface_guid`, `approved_lan`, `dhcp_server` and the link-address field `bssid` to the observed private-interface values. This last field identifies the ingress adapter at Ethernet level. Supply sample path, digest, unfiltered status and the COM8 recovery paths below. The runner arms dumpcap and a WinRT tether-client observer before installation or reset. It saves the complete pcapng, counters, association history, private manifest, UART and tail receipt under `PRIVATE/hotspot/CASE`.

Run the cold case with the temporary credentials path. Bind the sole observed tether client to the station MAC in the captured DHCP ACK on that adapter. Set `station_mac` to that value and `lease_policy` to `observed-station` in the subsequent private inventory. Keep `board` null. At each accept, the peer checks the incoming numeric address against the private subnet, Windows route and station neighbor on the selected interface. It uses that actual address in NETINFO. This supports DHCP lease changes during boot or reassociation. The analyzer checks the accepted addresses against captured leases. A lookup or identity mismatch fails closed and consumes the reservation.

For authenticated loss, the first TCP connection can remain open at Windows after disassociation. The fixture accepts TCP EOF. It can also close its owned first socket once COM8 has reported station loss and the Windows tether-client history shows the same station departing after that leg started. The peer records which closure occurred before accepting the replacement.

Capture and functional verdicts are recorded independently. Read every packet with name resolution disabled and decode the VLAN, network, transport and DHCP headers. Treat a station DNS query to the host as egress. Count unique TCP openings across duplicate observations and retransmissions. Inspect capture continuity, full lengths, dropped packets and association epochs. Preserve Windows background traffic attribution.

Stop the owned session after recovery and verify the prior settings. Remove the temporary credentials after the publication privacy checks. The measured campaign used the existing firewall configuration.

```text
powershell.exe -NoProfile -File hotspot.ps1 stop PRIVATE/hotspot
```

### Earlier UniFi capture procedure

Prepare a **private** inventory JSON from the controller, selected interface and parsed sample. Supply these fields.

| Fields | Source |
| --- | --- |
| `host`, `interface_index`, `approved_lan` | Selected Windows interface address and index and the approved RFC 1918 network prefix |
| `board`, `station_mac`, `bssid`, `dhcp_server` | Verified station, serving AP association and DHCP service for that network |
| `capture_mode`, `ap_alias`, `capture_interface` | Use `ssh` with an enrolled AP alias and the inventoried AP capture interface, or `console` with an authenticated Network capture session |
| `sample`, `sample_sha256` | Relative path and digest of an actual short private export from that observation point |
| `boundary`, `direction_verified`, `unfiltered` | Record the actual scope. Use `serving-ap-decrypted-station` only for complete post-decryption station visibility including local forwarding. Use `uplink`, `gateway` or `endpoint` for those narrower scopes. Record the two observations as JSON booleans. |
| `identity_log`, `guard_reference`, `recovery` | Absolute paths to the accepted COM8 identity record, complete private Guard reference and matched ordinary #049 recovery directory |

Run from the experiment directory. The private credentials argument is the existing JSON file path. The case names are `cold`, `positive`, `identity`, `pending-loss`, `channel-loss`, `held` and `linger`.

```text
python -B local_campaign.py PRIVATE run CASE INVENTORY MATCHED CREDENTIALS
python -B capture_analysis.py PRIVATE CASE INVENTORY MATCHED
```

The runner starts the peer, freezes the manifest and waits for capture readiness before the board procedure. It checks the board and backup, installs the matched factory application and provisions only after the boot ELF and remote RAM-storage acknowledgement. A 252-second UART window covers the 240-second board watchdog. The runner retains five seconds of tail and preserves failure evidence. It verifies the current image before recovery, restores ordinary #049, rereads the Guard partition and checks a matched stateless recovery boot. If the installed image is unknown, the board procedure stops before another write. A timeout alone supplies no retirement evidence.

The SSH path uses the AP's own tcpdump without a capture filter, full snap length and a 495-second remote watchdog. It leaves an existing tcpdump session alone. In console mode the private case directory receives `capture-request`. After the operator sees the intended recorder running, write `ready.json` with the request's `token` and `continuous: true`. On `stop-request`, export the original capture to `ap.pcap` (pcapng is also accepted) and write `stopped.json` with the same token, actual integer `drops` and observed `continuous` status. Use an atomic rename for each reply. Readiness and export each have a 90-second handoff window. Unknown drops, lost coverage and early stops leave the traffic gate inconclusive.

For the bounded traffic verdict, save the association review in the private case directory as `association.json`. Bind `capture_sha256` and `manifest_sha256` to the case receipt. Supply one `epochs` entry per observed association, two for a loss case. Each contains the observed `station_mac`, `bssid` and `bidirectional` boolean. Keep the underlying AP association history and any mapping of observer time to host time private. Record any observation gap as discontinuous. The importer uses tshark with name resolution disabled and inspects pcapng capture-filter and interface-drop options. [pcapng option definitions](https://www.ietf.org/archive/id/draft-ietf-opsawg-pcapng-05.html#section-4.6)

### Reproducing the stress builds and host checks

Prepare a fresh lab from the verified #049 source, then run `stress_profile.py LAB IDF` once. The script checks the pinned lwIP source before generating the instrumented copy in that lab. With the pinned build environment from #055, run `build.ps1 LAB held` and `build.ps1 LAB linger`. The effective build configuration includes the Rust feature and CMake profile alongside sdkconfig. Both run the ELF routing audit. The linger audit checks the caller of the deferred-close marker and the semaphore-wait call from the lwIP message dispatcher.

```text
python -B local_artifacts.py
python -B test_local.py
python -B test_host.py LAB
python -B verify_evidence.py
```

The local controls use synthetic captures and loopback. Before publication run `local_privacy.py BASE CREDENTIALS PRIVATE_INVENTORY PRIVATE` against the staged blobs. Raw serial TX, private manifests, keys, station inventories and packet captures stay in the private workspace. [Hardware and capture results](../../docs/engineering/059-local-hardware-results.md)
