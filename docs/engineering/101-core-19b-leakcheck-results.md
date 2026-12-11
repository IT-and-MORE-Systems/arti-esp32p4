# #101 results: core Phone 19b (batched SUB) over Tor, and the first outside leak check

Assignment: [#101](101-core-19b-leakcheck.md). COM8, core `2b814e1` (feat/phone-19b-batch-sub, read
only), Arti lab as #100 (no lab change for the board). Runs:
[`evidence/runs-101.json`](../../experiments/arti-p4-desk/evidence/runs-101.json). 5 of the 6
granted bootstraps (ledger 48): t101w1, t101w2, t101c (Part A), t101bc, t101bs (Part B).

**Step 0**: PR #19 merged with merge commit `fb4af99e` (parents `566567ba`, main before, and
`f5295f66`, the PR head).

## Part A: core with batched SUB. PASS

**Adaptations.** The core built against the desk app unchanged (core API v1 as before). Two
things were needed: (1) the core's own wolfssl submodule had to be initialised in the new
checkout (`git submodule update --init`, pinned `3c5eead`, the same as with b329744; not a desk
change); (2) the desk app sets every log tag to WARN, so the core's `SUB` tag is set to INFO to see
its line. Added for Part B only: one private row with the board's LAN address and gateway
(`SG101 lan`), printed to the private capture, never published.

| Seconds since the app started | #100 w | #100 w2 | **t101w1** | **t101w2** | #100 c1 | #100 c2 | **t101c** | t101bc |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Tor ready | 15.8 | 15.1 | 15.2 | 15.3 | 43.0 | 43.3 | 41.5 | 45.2 (*) |
| Core starts (relay_connect) | 17.5 | 18.1 | 17.7 | 17.6 | 44.8 | 44.8 | 42.9 | 46.8 |
| Onion stream open (took) | 30.1 (14.3) | | 25.9 (9.8) | 28.0 (12.6) | 51.2 (6.1) | 48.2 (3.0) | 47.1 (5.0) | 49.8 (3.9) |
| `SUB: subscribed 10 queues in X ms` | (one round trip each, 20 to 22 s) | | 4986 | 2872 | | | 2063 | 2186 |
| **Relay online (ready)** | **55.6** | **54.3** | **34.1** | **34.6** | **83.1** | **69.7** | **51.3** | 56.2 |

(*) t101bc: one stored Guard did not answer; #100's replacement after 3 s (not seen on the board
before) started a fallback at 3.2 s, and the clock was accepted after 3.9 s (8.8 s since the app
started, about 3 s later than usual) instead of waiting for a 20 s timeout and a new round.

Every run: 14 SUBs in 1 block, 2 answer frames, 10 subscribed, **4 refused** by the relay (ERR),
0 without answer. The 4 refusals are the same queues the old core reported as "Subscribe failed
after retries" (2 lines per run with b329744): queues the relay no longer knows. INCONCLUSIVE which
contacts they belong to (the core logs no ids). From the end of the relay handshake to the last
answer: 2.1 to 5.0 s, where the old core needed 20 to 22 s. Relay online **20 to 21 s earlier
warm, 18 to 32 s earlier cold**. The rest from Tor ready is the onion connection (3 to 13 s,
network) and the TLS and SMP handshake (2 to 4 s).

**Messages exactly once.** Short C2 (`attach`, no reset): 2 each way, all once, none missing or
twice. The 30-minute soak of Part B: 6 to the board and 10 from it, all once; the 2 messages to
each contact sent during the link loss arrived in order. After the link loss the core subscribed
again in 1.8 s; another reconnect at 674 s without a link loss (1.9 s) has no cause in the logs:
INCONCLUSIVE.

## Part B: outside capture on the Dream Machine. PASS

From the PC (key login), only the allowed commands: `ip -br addr` (the LAN is `br0`), tcpdump of
the board's IPv4 address or MAC into /tmp for 45 min, scp to the private folder, `rm` of that file.
One more read-only command than listed was run after the delete (`test -e` to confirm the file was
gone). Capture: 13,751 packets, 0 dropped. During it: a cold start (t101bc), a warm reset and 30
minutes of messaging with receipts and a 30 s software link loss (t101bs). The relay list (14,022
address:port pairs) is the union of two verified consensuses fetched before and after by the host
twin, plus the built-in fallbacks. Script: [`leak101.py`](../../experiments/arti-p4-desk/leak101.py)
(counts only); capture, addresses and list stay private.

| Category | Packets | Note |
| --- | --- | --- |
| TCP to a relay in the verified consensus or the fallback list | 13,656 | 19 connections opened by the board, 10 distinct relays |
| Any other TCP | **0** | |
| DNS (UDP or TCP 53, 853) | **0** | |
| NTP | 0 | |
| Other UDP (DHCP excepted) | 0 | |
| DHCP | 12 | 6 from 0.0.0.0 to broadcast before a lease: 3 address acquisitions (restart, reset, link loss) |
| ARP naming the board | 83 | 75 from the board, 8 to it |
| IPv6 (RA, RS, ND, MLD, any) | 0 | |
| Multicast or broadcast (mDNS, LLMNR, SSDP, NetBIOS, IGMP) | 0 | |
| Unclassified | 0 | the 6 pre-lease DHCP packets were first unclassified and are explained above |

**Against the board's own counters.** Cold boot: the board counted 0 TCP outside Tor, 0 DNS, 0 UDP
and 2 DHCP; the capture shows 8 connections, all to relays, and 2 DHCP. Soak boot: board 11 TCP
connects, 0 DNS, 0 other UDP, 5 DHCP; capture 11 connections opened, all to relays, 4 DHCP. The
fifth DHCP message is a RELEASE that lwIP sent after the link was already down (the board's log
shows it after `eth_link down`): it never reached the wire. The counts agree.

**The limit.** The Dream Machine sees everything between the board and the internet and every
broadcast or multicast on the LAN, but not unicast from the board to another LAN host on the same
switch. The board's own counters cover that case (no other TCP target, no UDP other than DHCP).
