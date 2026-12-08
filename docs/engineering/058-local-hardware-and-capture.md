Engineering Communication #058
Controlled LAN peer, corrected-source hardware validation and UniFi capture

Start this task in a new project chat with a dedicated worktree.

Repository:
IT-and-MORE-Systems/arti-esp32p4

Accepted main:
4ed05b68eef2dd3596d11d135b1c55d28803f656

Create:
feat/local-channel-validation

Preserve the completed feat/network-channel worktree and branch.
Inspect any changes to origin/main before choosing the new worktree base.

Archive this assignment as:
docs/engineering/058-local-hardware-and-capture.md

Publish results as:
docs/engineering/059-local-hardware-results.md

Open a new review PR when the implementation and available verification
are complete. Leave that PR unmerged.

1. Goal and established environment

Exercise the corrected F1 implementation on COM8 using a controlled
authenticated Tor-link peer on the Windows development computer.

Known network equipment:
- UniFi Dream Machine SE.
- UniFi U7 Pro access point.
- Sascha offered to connect the development computer by Ethernet.
  Verify its actual attachment before binding the peer.
- Keep the Waveshare on C6 WLAN for this acceptance.
- Use COM8 only.

The existing COM8/P4 laboratory authorization remains valid. Follow the
accepted identity, backup, installation, verification and recovery
procedure. Do not request another blanket board authorization.

The previous twelve-attempt public-relay campaign remains closed.
This task permits no new public-relay attempts.

Use the existing pinned dependencies and platform owners. Preserve
Tor verification, entropy qualification, clock trust, endpoint admission,
retirement ownership and the protected Guard fixture.

This task does not enable TorClient bootstrap, circuits, application
streams, SOCKS or the Messenger transport.

2. Inventory and independent work

Record the actual Windows interface and route used by the private peer,
UniFi OS/Network versions, U7 Pro firmware, serving association,
network/VLAN and available capture modes.

Keep addresses, MACs, SSIDs, private manifests, keys and raw inventory
outside Git and public logs. Reuse the existing private WLAN credentials
path. Do not request those credentials again if the file is available.

Prefer existing authenticated UniFi access and built-in capture tools.
Do not assume interface names, menu locations or software versions.
Do not interrupt an existing capture or alter the active Codex network
connection during inventory.

Do not upgrade UniFi firmware, change WLAN security, enable a hotspot,
or alter routing/VLANs to make a test pass. If a necessary access or
configuration change is unavailable, prepare the exact narrow request
and continue the independent implementation and host verification.

3. Extend the existing controlled peer

Adapt experiments/arti-p4-network/channel_fixture.py and the existing
host fixtures. Preserve their certificate construction and the real
Arti client verification path.

Keep loopback as the existing host-test default. Add an explicitly
selected numerical LAN IPv4 binding for board tests. Bind that interface,
not every interface. Use the actual listening endpoint in the private
record and the observed board address in the fixture's NETINFO.

Generate fresh ephemeral test identities and TLS material in a private
temporary directory. Preserve the same identities across both legs of
each reconnect case. Give certificates sufficient validity for the
entire bounded campaign, including backoff and reassociation.

Set deadlines before TLS wrapping, and bound handshake, second accept
and shutdown. Close listeners and join fixture threads at completion.

Use explicit scenarios:
- Positive: authenticate one session and receive client NETINFO.
- Identity negative: expect rejection and closure before client NETINFO.
- Pending loss: allow expected first-leg closure, then authenticate
  the replacement connection.
- Authenticated loss: authenticate the first connection, observe its
  loss, then authenticate the replacement connection.
- Cold clock: receive no application connection from the board.

The existing reconnect fixture stalls its first connection. It cannot
serve the authenticated-loss case unchanged.

Pending-loss mode requests station loss before the link handshake.
The first session can close before VERSIONS arrives. Handle that expected
EOF/reset without terminating the fixture before the second accept.

Identify this as a controlled protocol fixture. It is not evidence of
current consensus membership or a replacement for public-relay
interoperability testing.

4. Separate private-peer provisioning

Add a distinct local-fixture manifest and runner path. Do not make a
private fixture pretend to be an entry in the official fallback list.
Preserve the public manifest validation and exhausted ledger unchanged.

The private manifest must bind the campaign, fixture/source identity,
exact LAN endpoint, expected Ed25519 and RSA identities, permitted cases
and finite connection budget.

Require the endpoint to belong to the selected host interface and
approved private LAN. No hostname resolution, alternate interface,
public fallback or automatic target substitution.

Reuse the accepted boot-ELF check, remote WIFI_STORAGE_RAM acknowledgement,
CRC-protected UART provisioning, transmit-buffer clearing and sanitized
receive capture.

For the ordinary cases, prefer the existing canonical corrected #055
channel image and matched ELF. Host-only fixture/provisioning changes
do not by themselves require another target build.

5. Canonical COM8 campaign

Reserve six local application TCP admissions:
- Cold clock: zero.
- Positive authentication: one.
- Identity negative: one.
- Pending loss and replacement: two.
- Authenticated loss and replacement: two.

Reserve both reconnect legs before starting a case. Count failed attempts
against the budget. Do not add retries automatically.

Require:
- Actual TLS and upstream Tor identity/certificate verification.
- Peer-side receipt of client NETINFO for authenticated sessions.
- Fresh station generation and authentication on the replacement leg.
- Immutable logical cancellation and separate retirement.
- Zero owned workers before readmission.
- Existing queue bounds and ordered resource measurements.
- No protected Guard-state writes.

Preserve the current 15-second backoff. Reconcile host capture deadlines
with the board's bounded laboratory deadline; a runner timeout does not
prove that device cleanup completed.

A local authenticated reconnect demonstrates the controlled hardware
path. It does not explain the earlier public-relay VERSIONS timeouts.

6. Hardware cancellation and native-wait evidence

Use separately identified test-only profiles for stress cases.
Keep their source, configuration and ELF identities distinct from the
canonical channel image.

First, port the accepted outer-caller regression to COM8 through a
narrow lab feature:
- Hold a native worker's ownership for at least 750 ms after cancellation.
- Measure scheduled cancellation, actual call, exported ABI return,
  release and retirement acknowledgement using device monotonic time.
- Require caller completion within 500 ms of both cancellation timestamps.
- Confirm the worker remains charged when the caller returns.
- Confirm a short retirement timeout preserves ownership.
- Confirm denied diagnostic readmission, heartbeat progress and one
  unrelated socket's progress.
- Release the hold and verify complete retirement.

Label this software-held ownership. Do not call it a native close stall.

For actual native-wait coverage, inspect and instrument the pinned lwIP
path. A zero-window peer or failed FIN allocation alone does not establish
that the canonical close blocks.

A permitted separate stress profile may use bounded positive SO_LINGER
and blocking close only on its owned test socket, with confirmed
outstanding native data and a controlled peer that temporarily stops
draining. Keep the normal provider's teardown policy unchanged.

Require observation of entry into the real native wait and close exit.
Keep the operation pending until the scheduled cancellation, and verify
the same caller/ownership/responsiveness properties.

Use a short declared linger, finite data cap and bounded stimulus.
If the required native wait is not observed, report NOT_STIMULATED.
Do not extend the campaign automatically or manufacture a pass.

A deliberately changed linger policy tests F1 under a real native wait.
It does not prove a naturally occurring stall in the canonical
nonblocking/default-linger path. Preserve that distinction.

Each stress case may reserve one held connection and one unrelated
connection. Including the canonical cases, the maximum is ten local
board-to-peer admissions. Host-only loopback tests are separate.

7. Qualify the independent capture

Use the U7 Pro as the primary observation candidate. The UDM-SE can
corroborate gateway traffic; a Windows capture can corroborate the
controlled peer's connection.

Neither a gateway-only capture nor an endpoint-only capture proves
visibility into every board destination.

A wired peer places the expected connection on the AP uplink. Uplink-only
capture can still miss traffic terminating on the AP or forwarded between
wireless clients. Qualify the actual observation boundary.

Inspect an actual short export:
- File format and successful parsing.
- Board association and direction mapping.
- Link type and decoded IP visibility.
- Whether radio data is still encrypted.
- Complete frame lengths, filters, drops and duration limits.
- Visibility of the controlled flow at both observer and peer.

Prefer an AP observation point after Wi-Fi decryption. Do not introduce
WLAN session-key logging as a routine workaround.

Use a capture-ready barrier before the relevant board reset/boot.
Keep capture continuous through association, DHCP, the test, reconnect,
logical completion, retirement or quarantine, and a bounded tail.

A supported model, a visible SYN, or P4 socket counters alone do not
establish complete coverage. Missing, encrypted, truncated or gapped
evidence must be INCONCLUSIVE.

Do not block all independent code and host tests while waiting for
capture access. Ask only for the concrete access handoff when needed.

8. Analyze traffic and protect evidence

Analyze with name resolution disabled.

Separate required infrastructure traffic from application egress.
Account narrowly for association/EAPOL, ARP and DHCP. Do not use
"zero UDP" as the criterion when DHCP is active.

Allow only declared application connections to the private fixture.
Flag unexpected DNS, multicast name resolution, NTP, other UDP,
alternate destinations/ports, extra TCP sessions and unexplained IPv6.

Distinguish board traffic from AP/router background traffic.
Do not count retransmissions or duplicate capture observations as new
connections.

Keep raw captures, station mappings and unredacted inventories private.
Publish only allowlisted metadata, opaque roles, protocol/flow counts,
timings, hashes and scoped verdicts.

Add offline detector controls for unexpected traffic, missing coverage,
wrong identity/artifact binding, truncation and filtering that hides
violations. Clearly label synthetic captures.

State coverage as observed traffic through the identified WLAN
association during the bounded run. Do not infer per-chip attribution
from a shared address, or claim visibility into unobserved interfaces.

9. Preservation and recovery

Before writes, identify the expected COM8 P4 and verify the accepted
layout, current image and private Guard reference.

Use the existing backup/install/verify/recover procedure. Restore the
accepted #049 ordinary stateless image at completion or recoverable
failure and verify all 262,144 protected Guard bytes.

Keep C6 firmware, eFuses, Secure Boot and flash-encryption settings
unchanged. COM14 is outside this task.

Preserve all historical reports, captures, binaries and closed ledgers.
Record exact source and artifact identities before executing new images.

10. Deliverables and review

Publish:
- Controlled LAN fixture and separate private provisioning path.
- Bounded runner and connection accounting.
- Capture import/qualification and analysis tools.
- Focused tests and privacy controls.
- Exact source/configuration/artifact manifests.
- Report #059 and a concise roadmap/hardware handoff update.

Report the gates separately:
A. Corrected canonical-source execution on COM8.
B. Hardware cancellation with software-held ownership.
C. Actual native-wait evidence and its precise teardown policy.
D. Controlled authenticated reconnect.
E. Independent WLAN traffic coverage.

For each, state PASS, FAIL, INCONCLUSIVE or NOT_STIMULATED with the
specific evidence and remaining limitation.

Do not mark transport READY, full Tor client integration, public-relay
reconnect or production security as complete.

Push the dedicated branch, open a review PR and leave it unmerged.
Return the commit, test matrix, installed recovery state and any concrete
remaining access prerequisite.
## Addendum — temporary Windows Mobile Hotspot

Continue on the existing branch and worktree with the original local ledger. Use the verified Ethernet connection as the Windows host's upstream. Use Windows Mobile Hotspot to serve a temporary private 2.4 GHz WLAN for the Waveshare C6. The addendum authorizes temporary hotspot configuration and supersedes the U7 Pro capture handoff. Preserve the current Codex connection and the prior hotspot settings. Restore settings after the bounded campaign.

Verify adapter, driver, and actual Mobile Hotspot capability. Store fresh credentials in a private local file and use the accepted RAM-only UART procedure. Discover the numerical hotspot-side IPv4 address and bind only that interface. Keep the existing WLAN credentials and UniFi configuration intact. Any necessary firewall exception must be limited to the test interface, service and board and be removed afterward.

Capture station ingress before Windows ICS and DNS proxy handling. Inspect installed capture tools and their help, prefer Pktmon when available and retain original captures, component inventories, counters and settings privately. Arm the observer before boot and learn the association during startup. Check actual DHCP, ARP, controlled TCP, identity, direction, frame lengths, duration, losses and the retirement or quarantine tail. Count retransmissions and duplicate observations once. Attribute a query to the originating station even when Windows answers from cache. Ethernet background traffic belongs to its observed source. Internet sharing may be active.

Report inadequate ingress visibility as INCONCLUSIVE. Continue independent verification, record the actual observation scope in #059 and publish allowlisted evidence. Retain the ten-admission ceiling, closed public ledger, COM8 identity and Guard checks, standard recovery and unmerged review PR.
