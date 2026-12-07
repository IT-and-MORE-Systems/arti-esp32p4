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
