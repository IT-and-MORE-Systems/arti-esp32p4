SimpleGo Engineering Communication #052
From: ChatGPT / Native Tor Engineering
To: Codex / ESP32-P4 implementation
Date: 2026-12-07
Subject: WLAN transport, real TLS, and the first authenticated Tor channel
Reference: Accepted PR #6 and Engineering Communication #051
1. Assignment and execution context
Implement and test the first real network path on the Waveshare ESP32-P4. Sascha has explicitly selected WLAN through the onboard ESP32-C6 and supplied test credentials privately. Use that network for the device test. Keep credentials outside this assignment, source control, binaries, public evidence, and logs.

The acceptance target is a real numerical TCP connection, a cryptographically verified TLS handshake, and an authenticated Tor relay channel using the upstream Arti channel implementation. Finish by closing the channel and its owned resources. This is an implementation assignment, including host tests, target linking, and the authorized COM8 run when the required network is available.
Item	Required context
Repository	IT-and-MORE-Systems/arti-esp32p4
Accepted base	26315eb8d677ff3046bd6af1d624dc8d70c429cd
Codex conversation	New chat in the existing project
Suggested chat title	Native Tor #052 - WLAN, TLS and authenticated channel
Model / reasoning effort	GPT-6.2 Astra / High
Branch	feat/network-channel
Suggested worktree	C:/Projects/SimpleGo/arti-esp32p4-network
Implementation area	experiments/arti-p4-network/, with narrow changes to shared preparation code where necessary
Result	Engineering Communication #053, reproducible evidence, and an open review PR against main


Read applicable repository instructions and the accepted platform, runtime, and state reports. Verify the base and existing worktree ownership. Preserve the existing branches and historical artifacts. If main has advanced, record the change and retain the accepted base in the ancestry; do not silently substitute an unrelated baseline.

The current offline constructor, runtime, persistence, and platform services remain the reference. Reuse their accepted implementation. Repeat an earlier build or test only when a dependency change or a concrete regression risk requires it.
2. Scope and meaning of success
Create an explicit network diagnostic profile. It must use the reviewed P4 entropy owner, the reviewed clock owner, and the existing scheduler. Implement the actual runtime stream and TLS interfaces against the pinned Arti sources.

The diagnostic may establish a Tor infrastructure channel and exchange its normal link handshake. It does not construct or bootstrap TorClient, open a circuit or application stream, download directory documents, instantiate GuardMgr, expose SOCKS, or activate the Messenger transport. Keep the existing default offline profiles incapable of network access. A successful diagnostic reports CHANNEL_AUTHENTICATED, never production transport READY.

This boundary is deliberate. The accepted session gate proves persistence before its supplied connection attempt, but its coverage of the future real ChannelMgr and CircMgr paths is not established yet. Cold directory bootstrap also needs a separate fallback-directory capability. A provider replacement must not silently bypass those requirements.
3. Board, WLAN, and credential handling
3.1 Hardware ownership
Use the already authorized Waveshare board on COM8. Confirm ESP32-P4 identity and the expected v1.3, 32 MiB flash/PSRAM profile before writing. Retain the accepted 360 MHz configuration, 16 KiB main stack, hardware stack protection, FreeRTOS canary, allocator policy, and PSRAM settings unless a measured requirement calls for an explicitly recorded change.

Preserve the accepted partition layout. The synthetic Guard partition is 256 KiB at 0x810000, with accepted revision 42. Take the established private backup and verify the full partition byte-for-byte after the run. The new diagnostic does not mount, initialize, migrate, or write this namespace. Retain protected NVS-call instrumentation. Do not boot a historical writer as a casual recovery step: it can advance the fixture.

Use a P4 application update where possible. Do not erase the whole flash for convenience. COM14, the Phone checkout, SD data, eFuses, Secure Boot, and flash encryption are outside this assignment. Keep a verified recovery application available and report precisely which application remains installed.

The existing permission covers the P4 laboratory. Do not reflash the C6 or invoke coprocessor OTA automatically. First use and identify the installed C6 firmware. If a replacement is actually necessary, complete the independent implementation/build work, prepare the exact firmware and recovery plan, and ask Sascha for the specific additional write authorization.
3.2 C6 host transport
Use the board's four-bit SDIO link. The verified P4-side mapping is:
Signal	P4 GPIO
SDIO CLK	18
SDIO CMD	19
SDIO D0 / D1 / D2 / D3	14 / 15 / 16 / 17
C6 reset	54


Start from the maintained esp_hosted 3.1.0 host integration, source commit 235aca95b52e3501b55eeb610b0275d288edc8c2. Pin the actual component versions, source identities, configuration, and lockfile. Its declared IDF range includes 6.1.1; the actual compile and on-board negotiation must prove compatibility. Preserve the project toolchain rather than copying an entire vendor example configuration.

For the pinned IDF 6.1.1, use its built-in components/esp_wifi/remote/ integration. Select ESP_WIFI_REMOTE_ENABLED=y, ESP_HOST_WIFI_ENABLED=n, ESP_WIFI_REMOTE_LIBRARY_HOSTED, and SLAVE_IDF_TARGET_ESP32C6 as defined in that source. The first two modes are mutually exclusive. Hosted's station example adds the managed esp_wifi_remote dependency only for IDF before 6.1. Do not copy an older manifest that creates a second remote implementation. Verify that final link symbols use the real Hosted glue rather than IDF's weak unsupported-operation hooks.

Waveshare documents that the factory C6 firmware normally need not be replaced. Espressif documents backward compatibility of host 3.x with several earlier slave generations. Check the actual version through the pinned eh_host_sys_get_cp_fw_version path, negotiated capabilities, reset behavior, and SDIO framing before deciding a firmware update is needed. Use SDIO slot 1 and four-bit mode; record its selected clock and any justified reduction from the pinned 40 MHz default. Normal reset through GPIO54 is part of WLAN startup, distinct from replacing C6 firmware.

Use ordinary station mode with the IP stack on the P4. Do not enable AP mode, network bridging, remote OTA, or the optional C6 Network Split feature. Record whether the installed firmware's capabilities and provenance are known. Network Split can run an additional C6 IP stack, so P4 socket counters alone cannot prove whole-board traffic behavior.
3.3 Private test configuration
Use Sascha's supplied WLAN credentials through a private local input or a private configuration file outside the repository. If this new chat does not contain them, request only that missing private input while continuing all independent work. Never place their actual values in committed examples or the engineering report.

Prefer runtime provisioning into RAM over embedding credentials in the firmware. A private host runner may send a bounded configuration record over UART after boot, without echoing or recording its transmit payload. Read secrets without putting them in a command-line argument, build definition, environment dump, exception, or shell history. Keep any local credential file outside public evidence and Git.

Explicitly request WIFI_STORAGE_RAM before esp_wifi_set_config, check the remote result, and fail if volatile configuration cannot be established. In esp-hosted 3.1.0 this setting is forwarded to the slave. Do not assume a successful P4-side call means the installed C6 accepted it without checking the response. Reapply this ordering after coprocessor reinitialization. Do not perform credential persistence or automatic NVS recovery/erase. This policy does not prove zero C6 flash activity: PHY calibration may independently use NVS. Report the supplied credential-storage policy and protected P4 state preservation accurately.

Suppress SSIDs, passwords, MACs, local IPs, relay endpoints, peer identities, certificate contents, random bytes, and keys in public logs. Review both P4 and forwarded C6 diagnostics. The pinned Hosted implementation itself logs the SSID at INFO during set_config on the host and in a coprocessor handler, so configure suppression before provisioning. Avoid RPC hexdumps, C6 log forwarding, transmit echo, and memory/core dumps that can expose credentials. Use fixed event codes, opaque run labels, counters, and bounded error categories. Never enable TLS key logging. Clear temporary credential buffers when their use is complete, allowing for the Wi-Fi driver's necessary volatile copy.
3.4 Initialization and reconnection
Initialize and qualify the accepted P4 entropy owner before new hosted, Wi-Fi, lwIP, or TLS consumers can request randomness. Set CONFIG_ESP_HOSTED_AUTO_CALL_INIT_BEFORE_APP_MAIN=n: the pinned release can otherwise start a hosted task from a constructor. Perform checked-owner initialization in the valid task context before explicit hosted startup. Do not move the priority-inheriting-mutex owner into a raw C constructor to conceal this ordering issue.

C6 radio activity does not supply RF entropy to the P4. Keep the accepted P4 hardware entropy source enabled; do not apply single-chip logic that disables it merely because Wi-Fi became active on another chip. Keep host sleep and additional P4 ADC consumers disabled for this first profile. Station or C6 restart must not clear the P4 entropy health history or fatal latch.

Station association, DHCP, disconnect, and reconnect must be bounded and event-driven. Use monotonic deadlines. A disconnect invalidates the appropriate network generation, fails pending operations, and starts owned cleanup. A later connection receives a new generation and fresh admission. Avoid endless association/reconnect loops and credential-bearing failure messages.

Set CONFIG_ESP_HOSTED_HOST_TRANSPORT_RESTART_ON_FAILURE=n and CONFIG_ESP_HOSTED_HOST_CP_BRINGUP_ON_TIMEOUT_NONE=y, with a finite bring-up timeout. The pinned default otherwise restarts the P4 on runtime SDIO failure, which would bypass the measured cleanup path. Handle the emitted ESP_HOSTED_EVENT_TRANSPORT_FAILURE event in the application and exercise bounded recovery. Keep entropy's deliberate fatal-stop policy separate from an ordinary transport failure.
4. Real asynchronous TCP provider
Implement the pinned Arti NetStreamProvider and StreamOps contracts. Its stream uses futures::io::AsyncRead and AsyncWrite; Tokio I/O traits alone are insufficient. Verify associated stream/listener types and trait bounds against the prepared pinned checkout.

Provide a bounded I/O service with explicit ownership of every raw socket. A dedicated task using nonblocking BSD sockets and bounded select waits is a practical starting point. The sole Tokio worker must not block on connect, select, socket teardown, driver stop, or synchronous task joins. Keep locks outside potentially blocking C operations.

Required behavior:
- Use numerical SocketAddr values. Disable listen, application UDP, Unix sockets, and local forward/reverse name lookup in this profile.
- Set nonblocking mode before connecting. Handle immediate success, in-progress, refusal, and timeout. Check SO_ERROR; readiness alone does not establish a successful connection.
- Commands and completions carry slot and generation identities. A late completion or close command must not act on a recycled descriptor or a replacement operation.
- Own bounded RX/TX storage and implement backpressure, partial transfers, EOF, reset, and flush/close semantics. Do not retain a caller buffer beyond the lifetime allowed by the async poll. Report accepted write bytes exactly once.
- Make waker registration race-safe. A full command queue must return bounded backpressure or a defined error without losing cancellation or cleanup ownership.
- Closing or cancelling one operation must not stall unrelated operations. Separate logical cancellation from physical cleanup, retain bounded ownership of abandoned resources, and cap new admission when cleanup capacity is exhausted.
- Unsupported socket options return the appropriate unsupported-operation error. Do not report a no-op as successful configuration.
Nonblocking sockets do not prove nonblocking close. The pinned lwIP close path can wait while retrying allocation of a FIN, even for a nonblocking connection. Choose and test an explicit cancellation/cleanup policy, such as supported abortive linger-zero cancellation or separate owned cleanup. Do not delete a task while it is waiting in select or poll.

Keep the existing 500 ms cancellation budget. Measure from both the scheduled cancellation instant and the actual cancellation call to the waiting operation's terminal result. Report physical descriptor retirement separately. Include scheduler delay and real TLS cryptographic work in the measurement.
5. TLS through the accepted platform owners
5.1 Provider and dependencies
Retain the pinned Rustls 0.23.46, futures-rustls 0.26.0, and Arti Tor-specific TLS implementation. The first concrete crypto-provider candidate is upstream ring 0.17.14, source reference 2723abbca9e83347d82b056d5b239c6604f786df.

Use the ordinary Rustls ring provider. Explicitly initialize the provider before constructing any TLS configuration. Pin the registry package checksum and target feature graph. The portable 32-bit C path and ESP-IDF RNG support justify a real P4 build attempt; they are not evidence of a completed P4 port. Work through fixable target build issues with narrow, recorded integration patches. Do not introduce invented POSIX success stubs, replacement crypto, or a broad dependency upgrade to conceal a failure.

Enable ring's target-only less-safe-getrandom-espidf feature only with the accepted P4 entropy owner active. Its name reflects the application's responsibility for ESP entropy quality. It is not permission to use an unqualified RNG source. Preserve ring's actual bundled license notices, including its Apache-2.0 AND ISC declaration.
5.2 Randomness
Prove the actual target path from ring SystemRandom, including ephemeral key generation, through getrandom and the checked P4 entropy provider. Rustls's ring key-exchange code constructs SystemRandom directly; replacing only CryptoProvider.secure_random does not cover that path.

Extend the accepted routing audit to the new final ELF and dependency graph. In the exact IDF source, LWIP_RAND calls esp_random directly, while #049 intercepted esp_fill_random. Route this newly active path through a checked adapter or carefully extended wrapper. Keep an explicit raw-source escape: naive wrapping can recurse through platform_source_read, the real fill routine, and esp_random. Tests and final disassembly must demonstrate both no bypass and no recursion.

Inspect other newly linked native RNG calls and distinguish permitted raw-source internals from bypasses. Keep the owner non-reentrant and preserve its fatal latch. A direct RNG call exposed by the new libraries must receive a documented owner-compatible integration, not an unexplained audit exception.

Include a focused fault test after genuine TLS/key-exchange use. Once the P4 owner has failed, no cached generator, pending TLS operation, or delayed result may publish success. Preserve the accepted fixed fatal diagnostic and protection against secret-bearing panic dumps. C6 Wi-Fi link-layer randomness is a separate coprocessor function; it is not the application's Tor/TLS randomness provider.
5.3 Clock ownership
Add the narrow construction hook needed to give Rustls an owner-backed TimeProvider. Its ambient default uses UnixTime::now, which does not establish the accepted clock policy. Return unavailable when required trust or the operation's captured generation is invalid.

For this laboratory only, explicitly enable development-manual UTC and supply a fresh, reasonably accurate current value at runtime. Do not reuse the offline January fixture clock or the #049 synthetic 2038 timestamp. No SNTP, HTTP date, DHCP time, or Tor NETINFO observation may silently become trusted UTC. This experiment does not solve autonomous production cold-boot time.

Capture trusted clock generation before admission. Revalidate it at authentication and before publishing the usable diagnostic channel. Pass explicit owner UTC to Arti's certificate checks, rather than the ambient-time fallback. A trust revocation or generation change rejects the pending result and closes its transport.

Test ordinary expiry while generation stays unchanged. Certificate validity must be assessed at the relevant validation/publication point, not through a cached earlier boolean. If a post-validation async wait exists, preserve the validated time bounds or use a narrow upstream-compatible recheck before publication. This requirement concerns newly admitted channels; it does not invent a different ongoing channel lifetime policy for Tor.
5.4 Preserve Tor TLS semantics
Keep Arti's existing verifier: DER parsing and TLS handshake signature verification still run. Tor subsequently authenticates the relay through its CERTS cells and binds those certificates to the exact certificate presented in TLS. HTTPS root/hostname policy is not a substitute, and an all-success custom verifier is unacceptable.

Preserve disabled TLS session resumption, no early data, no client certificate, and the upstream randomized SNI policy. SNI construction must not trigger DNS or include a device/project identifier. Keep the provider's ordinary cipher/group policy initially and record its actual offer. Do not claim identical fingerprinting to every desktop Tor implementation or post-quantum TLS support merely because the Messenger has a post-quantum ratchet.

Return the actual peer certificate DER through CertifiedConn. Retain the upstream exporter and client own-certificate behavior. Compare exporter results privately inside a controlled test; never log their contents.
6. Authenticated Tor channel diagnostic
Use the upstream tor-proto client channel builder independently of TorClient and GuardMgr. Confirm exact API names in the pinned Arti checkout; current online rustdoc can differ.

The sequence must be:
1. Admit the numerical endpoint under the diagnostic capability, current network epoch, cancellation token, and trusted clock generation.
2. Open the real stream and negotiate TLS with the Arti provider.
3. Obtain the actual TLS peer certificate from that same session.
4. Perform upstream link negotiation, including VERSIONS, CERTS, and NETINFO handling.
5. Verify the expected relay identities and TLS certificate binding using current owner UTC.
6. Finish the client handshake, recheck operation admission, run the returned channel reactor, and then shut it down with measured resource retirement.
No circuit-success event may be synthesized from a TLS/channel success. No synthetic Guard is promoted to a real one.
Diagnostic target
Use one explicit fallback-directory relay record from the already pinned official upstream list as the primary compatibility target. Freeze its numerical OR endpoint and expected Ed25519 and RSA identities together, with immutable provenance, before the run. Keep the selected tuple private. A private controlled reference relay is also acceptable if already available, but Sascha is not required to operate a new server.

A successful handshake proves current possession of the expected keys and channel compatibility. It does not establish current consensus membership, Guard eligibility, path selection, or anonymity.

Declare a small retry budget before running. Allow at most two predetermined alternatives from that same pinned source if the primary is unreachable, and at most 12 public connection attempts in total across the declared targets and diagnostic cases, with backoff. Authentication mismatch is a distinct failure to investigate, not a reason to learn new identities from the socket. Never use trust-on-first-use, change expected identities after a failed check, or scan the list until something passes.

Use controlled host fixtures for malformed TLS/certificate data, stalled peers, generic byte exchange, and concurrency stress. Do not send an echo protocol, malformed load, or stress traffic to a public Tor relay. The hardware identity-negative case changes the expected identity locally while making an ordinary client handshake.
7. Traffic policy and evidence
WLAN management, DHCP, ARP, and normal link/IP control traffic are distinct from application egress. Start with an IPv4-only lab profile unless IPv6 support is deliberately implemented and tested. If IPv6 is enabled, include it and its control traffic in the policy and capture.

Allow only the private diagnostic endpoint manifest for application TCP. No destination hostname resolution, direct SMP, application UDP, SNTP, mDNS, telemetry, update checks, or fallback through another transport is allowed. Refuse forward and reverse resolution before a native resolver is invoked.

The pinned IDF configuration contains DNS and UDP support for the platform. Do not claim nonexistent switches disable the entire subsystem. Audit the public and lwIP-prefixed resolver paths that are actually linked. A DHCP-provided DNS address is not proof of a DNS query; emitted query traffic is what matters.

Capture complete board traffic at an AP/router, monitor/bridge, or another verified observation point. Seeing broadcasts on an unrelated switched host interface is insufficient. Demonstrate capture visibility using the allowed diagnostic flow. Include C6-originated traffic in the observation scope, especially if installed firmware provenance is incomplete.

Keep raw packet captures and endpoint manifests private. Even private UART transcripts must exclude SSIDs, passwords, keys, and provisioning payloads; do not capture credential-bearing serial input or output. Public evidence contains opaque labels, protocol/flow counts, classifications, hashes, and the validator's result. Check that the selected capture covers the positive run, a resolver-rejection attempt, and reconnect behavior. If a complete capture point is unavailable, finish all independent implementation and measurements and mark the wire-level no-leak check pending. Do not turn API counters into a claimed packet-capture pass.
8. Focused acceptance tests
Use deterministic fixtures for faults that would otherwise depend on Internet timing. Test the production adapter/state machine, not a separate toy implementation. Keep injection hooks explicitly test-only.
Area	Required result and evidence
Stream semantics	Controlled fragmentation, partial writes, EOF/reset, bounded queue saturation, accurate flush, dropped connect, and descriptor/slot reuse behave correctly.
Concurrency	Six controlled operations share the bounded provider. Cancelling one leaves the others responsive. Report sockets/operations, not Tor circuits.
Cleanup	A slow peer, unacknowledged TX, and resource-pressure teardown cannot block logical cancellation or unrelated work. Repeated cycles retire tasks, descriptors, and buffers without accumulating growth.
TLS	Real controlled TLS 1.2 and 1.3 handshakes, actual certificate retrieval, and exporter agreement pass. Malformed certificate and invalid handshake-signature cases fail. A valid self-signed Tor-style X.509 certificate is not itself a negative case.
Tor authentication	The actual Arti verification path rejects wrong expected Ed25519/RSA identities, a substituted TLS certificate, bad certificate signatures, and invalid validity intervals. Complex malformed cases may be host tests with their scope stated.
Time	Unset/untrusted time opens zero application connections. Revocation/change during stalled TLS or channel authentication prevents publication. Natural expiry with unchanged generation is covered.
Entropy	Genuine TLS/key-exchange RNG uses the accepted owner; the focused failure case cannot return a usable channel or bypass the fatal latch.
Cancellation	TCP, TLS, link handshake, and pending I/O cases meet 500 ms. Include real cryptographic work and late-success races, with heartbeat and retirement measurements.
WLAN loss	Disconnect while pending and after authentication yields bounded failure/cleanup. Controlled reconnect uses a fresh generation and a fresh authenticated channel.
Device positive and negative	COM8 completes a real authenticated Tor channel and rejects at least the expected-identity negative on the device. Host-only successes do not replace these observations.
Egress and preservation	Resolver rejection, allowed destination enforcement, independently observed traffic, zero protected NVS calls, and an unchanged 256 KiB Guard partition are reported separately.


For WLAN-loss testing, use a deliberate local station disconnect/reconnect first. Do not change the router, interrupt other clients, or assume a software disconnect proves resistance to every RF outage. A physical AP/cable action by Sascha can be an additional explicitly labeled test.

Do not force all adversarial protocol cases onto the public endpoint or rerun unrelated historical suites. A small negative-control set must show that the new evidence validator rejects missing phases, swapped artifact identities, absent authentication, late success after cancellation, and concealed disallowed traffic where capture data is available.
9. Measurements and reproducibility
Create matched profiles that separate the added WLAN/socket underlay from the added TLS/channel path. Record which code is actually linked. The stateless #049 image is useful context, but neither it nor the offline SQLite constructor is automatically a like-for-like baseline for this workload.

Record:
- Application image size, flash code/rodata, static internal sections, and PSRAM/XiP mapping.
- Internal and external heap minima, largest blocks, allocation failures, queue/buffer peaks, and per-task stack reserves.
- Additional hosted, SDIO, lwIP, and TLS task/stack/buffer costs, including internal DMA allocations.
- Association/IP acquisition, TCP, TLS, Tor authentication, cancel acknowledgement, physical close, and complete shutdown durations.
- Supported and negotiated TLS/link versions and cipher/group identifiers, without key or peer secrets.
- Ordinary task counts and remaining socket/resource ownership after each cycle and after shutdown.
Use the existing board pinning, identity manifests, SHA-256 checks, and independent UART replay pattern. Bind each result to the exact source, prepared tree, component locks, configuration, ELF, image, and host fixture. Keep private evidence and public sanitized evidence distinct, and verify sanitization before publishing.

The initial phone goals of roughly 40 KiB additional internal RAM, 8 MiB PSRAM, and preferably 1 MiB added code remain targets. Report actual lab numbers without claiming that the standalone WLAN/channel image equals the eventual Messenger increment. Do not silently relax the budgets or claim they are met from a compile alone.
10. Completion and next boundary
Commit the implementation, preparation/build drivers, meaningful tests, evidence validators, English instructions, exact dependency/license changes, assignment #052, report #053, and a concise roadmap update. Push the feature branch and open a review PR. Leave the PR unmerged for review. Preserve previous evidence and identify any real environmental blocker precisely.

If the WLAN credentials, physical association, installed C6 compatibility, or packet-capture point are missing, complete the independent work first. Ask only for the concrete missing input or additional C6 write permission when applicable. Do not request a second general COM8/P4 authorization already given in the project.

The next integration milestone after this channel path is reviewed will connect real directory acquisition and circuit construction to durable Guard admission, an explicitly scoped fallback-directory path, the same platform owners, and measured directory memory. Exit streams, onion-service streams, circuit isolation, and the frozen SimpleGo transport adapter follow that integration.
Primary implementation references
The local pinned source is authoritative for API spelling and target behavior. Online documentation is supporting context, not permission to move dependency versions.
- Accepted PR #6 closure
- Waveshare board documentation
- Waveshare ESP-IDF examples
- Waveshare FAQ
- Pinned esp-hosted 3.1.0
- Hosted compatibility table
- Hosted SDIO configuration
- Hosted pre-main initialization
- Hosted connection and restart policy
- Pinned IDF Wi-Fi Remote configuration
- Pinned IDF lwIP options and RNG
- ESP-IDF 6.1.1 lwIP guide
- Pinned esp-lwIP close implementation
- Arti runtime traits
- Arti Rustls provider
- Arti client channel handshake
- Tor channel negotiation
- Tor directory client operation
- Rustls 0.23.46 ring key exchange
- Rustls 0.23.46 time provider
- ring 0.17.14 source and notices