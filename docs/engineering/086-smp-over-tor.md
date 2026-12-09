# Engineering Communication #086: First SimpleX connection over Tor on COM8

Archived as received. Results: [#087](087-smp-over-tor-results.md).

Talk to Sascha in German. Code, docs and commits in English. No em dashes.

Worktree: C:\Projects\SimpleGo\arti-esp32p4-bootstrap
Repository: IT-and-MORE-Systems/arti-esp32p4
New branch: feat/smp-over-tor from 4eb8718
Lab: D:/t82 or a new lab folder on D:. Board: Waveshare on COM8 only.
Never open COM14.
Read first: docs/engineering/085-directory-updates-results.md and the
SimpleGo transport header named below. Archive this text as
docs/engineering/086-smp-over-tor.md. Report is #087.

GOAL
The SimpleGo messenger core runs on the Waveshare board in TOR_STRICT mode
and exchanges messages over Tor with a SimpleX CLI on the PC. Nothing of
the board's traffic leaves Tor. Measure memory of Tor and core together.

REVIEW OF #085 (accepted, with these additions)
- Digest fix: both test vectors were recomputed independently by Master
  and are correct.
- Not in the report: the board now sends Accept-Encoding deflate only.
  Add this as a dated note to #085, with the reason and that the
  directory cache can see it. Do not shorten the report.

A. SIMPLEGO CORE, READ ONLY
1. Clone IT-and-MORE-Systems/SimpleGo into the lab, pinned to 5232f3f
   (feat/phone-14-transport). Use components/simplego_core and the
   components it needs (wolfssl, sntrup761, zstd) unchanged.
2. Never change those components and never push to the SimpleGo
   repository. If the core needs a change to run here, stop, describe it
   exactly and propose it for the Phone chat.
3. The frozen API v1 headers (sg_transport.h, sg_entropy.h, sg_time.h,
   sg_storage.h) are the contract. Do not change them.

B. TOR TRANSPORT (components/simplego_tor in this repository)
1. Implement sg_transport_t on Arti, following every rule in the header:
   partial reads and writes, timeouts on the monotonic clock, zero length,
   shutdown within 500 ms, close after shutdown, cancel_opens, streams
   ended by the transport, ownership transfer, epoch behaviour.
2. Names: onion names go to Arti's onion client. DNS names and IPv4
   literals go through an exit. Never resolve anything locally.
3. Isolation: streams with different isolation tuples never share a
   circuit (map each tuple to an Arti isolation token). Equal tuples may.
4. status(): fill state, detail and progress from the bootstrap and link
   state, so the Phone UI can show them later.
5. Device lifecycle (init, start, stop, network change) as defined in the
   header comments, with sg_platform_t.transport_mode_changed.
6. Conformance tests on the PC twin first: one test per rule in B1 to B3.

C. HEADLESS LAB DEVICE APP
A minimal device app for the Waveshare (no UI, no display): Wi-Fi, NVS,
Tor start from the stored state and directory, register the Tor
transport, set TOR_STRICT, start the core. Use the core's existing serial
commands or hooks for invitations and messages where possible. Relay
addresses and the Wi-Fi file stay in the private folder, by path only.

D. BOARD TESTS, LIVE TOR
At most 30 board bootstraps, at least 60 s apart. Stop and analyse after
two failures with the same cause.
D1. Through an exit: the board connects to our own SMP relay
    (smp.simplego.dev). The board creates a one-time invitation, the
    CLI on the PC (direct, no Tor) joins it, messages both ways with
    receipts.
D2. Through an onion SMP relay (a preset relay's onion address or our
    own, if the server has one). Same test.
D3. Isolation: two contacts on different relays. Show from Arti's
    counters that their streams used different circuits.
D4. No traffic outside Tor: over the whole run, every TCP connect of
    the board goes to a Tor relay or directory authority, no DNS, no
    SNTP, no other host. Count it in lwIP and report the numbers.
D5. Restart: warm start, the core reconnects over Tor, messages flow
    again, contacts and keys kept.
D6. One hour soak: a message every 5 minutes in both directions, one WLAN
    loss, at least one directory update. Every message arrives once.
For each run report: time to first relay connection, message round trip.

E. MEMORY OF TOR AND CORE TOGETHER (the Phone needs these numbers)
Free PSRAM, largest block and internal RAM above idle Wi-Fi: after
start, with contacts connected, during a handshake with
post-quantum keys, during a directory update, and the lowest values of
the whole run. Report Tor and core separately where possible.

F. SNAPSHOT SAVE PEAK
Write the directory slot straight from the old slot plus the new texts,
without staging the whole document in RAM. Target: Tor heap in the update
window at most 15 MB. Measure it in D6.

G. SMALL ITEMS
1. Upstream draft: say two tests, not one, in the Fix section. Remove
   internal references such as "#085". Check again today whether the
   defect was reported or fixed upstream. Do not submit anything.
2. Accept-Encoding: measure the decoder memory of zstd and xz for a diff
   and for a full consensus, and propose how the board could accept them
   like a standard client. Do not build it.

LIMITS
- No weakening of Tor: path rules, Guards, vanguards-lite, padding and
  all checks stay as in Arti. No fallback to direct, ever.
- No eFuse, Secure Boot or flash encryption changes.
- Normal app flash, no full chip erase. Keep nvs and phy_init.
- No Wi-Fi names, MAC addresses, private IPs, relay keys, invitation links,
  message text, Guard data or raw captures in the repository or in chat.
- Preserve failed results. Fix forward, no reverts.

GIT
Conventional Commits, split by module. Privacy check before every push.
Pushing feat/smp-over-tor is approved. Do not merge anything and do not
touch main. A draft PR to main is fine.

REPORT
docs/engineering/087-smp-over-tor-results.md, two pages at most. Start
with: did messages flow over Tor both ways, yes or no. Then the test
table, the memory table for Tor plus core, what is open, and the flash
method used. End with a short German summary here.
