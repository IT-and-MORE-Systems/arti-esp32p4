# Engineering Communication #095 results: the home relay by its onion address

Assignment and addendum: [#095](095-home-relay-onion.md). Numbers: `experiments/arti-p4-desk/evidence/runs-092.json`
(runs `c2h1`, `soakh1`, `adv1x`; field `pc_onion_probes_095`). Core `b329744`, read only.
The onion address is in Sascha's private file `C:\Projects\SimpleGo-private\095\home-onion.txt`
(full client addresses: `relays095.json` next to it).

**Merge.** PR #13 marked ready and merged with a merge commit: main `0e81993`, parents
`386a45b` (main before) and `8b748a0` (PR head). This branch starts from `0e81993`.

**VPS, Tor: no change.** The home relay already had an onion service: `tor@simplex`
(since 2026-11-12, single-hop, non-anonymous service mode) publishes port 5223 to
`127.0.0.1:5223`, which only the `smp-server` container listens on; its CA fingerprint is
the home relay's key. `tor@sentinel` serves the other relay (`sentinel-smp`), `tor@default`
a web site. On Sascha's answer (keep the existing service, single-hop is fine for a relay
whose public address is known) no torrc was edited and no Tor instance reloaded.

**PC checks (Tor Expert Bundle, `OnionTrafficOnly`), `probe095.py`:** 3 of 3 PASS at 09:07:39,
09:08:55 and 09:10:10: TLS 1.3, ALPN `smp/1`, chain of 2, the CA certificate hashes to the
home relay's key; 2.18 s, 0.30 s and 0.40 s.

**Board (image d6h: the home relay's onion address as the core's test relay, RAM only;
exit path off from the build).**

| Run | Result | Numbers |
| --- | --- | --- |
| c2h1 (attempt 18) | **PASS** | Board joins CLI H: 81.8 s; board invites, CLI I joins (first `/c` answered `sentConfirmation`): 22.1 s. 4 of 4 exchanges; board to CLI 8 of 8 once, all 8 delivered (receipts); CLI to board 4 of 4 once, CLI receipts 4 of 4. Link loss (`linkloss 30`): IP back after 33.0 s; 2 to H and 2 to I sent while down arrived once and in order, last 32.9 s and 39.5 s after the IP. `tt count` end: direct 0, tor 24 (onion 12). |
| soakh1 (attempt 19), 1 h | **PASS** | 12 of 12 exchanges (H and I alternate every 5 min); board to CLI 16 of 16 once and delivered, CLI to board 12 of 12 once; core receipt lines H 8, I 8, 0 unknown. Link loss at 31 min: IP back after 35.0 s, 2+2 once and in order (27.1 s, 33.1 s after the IP). 60 s receive watch: 0. One read error on the relay stream at 14 min: reconnect at once, onion stream open in 1.2 s, nothing lost. Board to CLI median 4.9 s (max 15.9 s), CLI to board 3.2 s (3.6 s). `tt count` end: direct 0, tor 86 (onion 18); board exit tries 0. lwIP 12 TCP connects to 3 relays, all in consensus; 0 DNS, 0 UDP other, 5 DHCP. One consensus update. No panic, no unexplained restart. |

Memory (c2h1 / soakh1): PSRAM free lowest 10.68 / 11.64 MB, largest block 5.77 / 9.44 MB,
Tor heap peak 14.92 / 13.33 MB, core and rest 2.52 / 2.15 MB, internal above idle 87 / 86 KB,
0 allocation failures. Tor ready 42.2 s and 42.3 s; clock from 3 Guards, waited 0 ms.

Side effects on contacts A, B and D (left as they are): reaching its queues on the home
relay again, the board received 2 messages from A and 2 from D that the CLIs had sent in
c2b1 (2026-12-10). The 4 board messages in A's outbox still wait: A's relay is listed by
name only, and the exit path is off (80 local refusals, no traffic).

**Addendum: the onion host advertised (Sascha, 09:36).** After the soak the ini was copied
(privately on the PC and as `/root/smp-server.ini.before-095` on the VPS) and the onion
name added after the public host name: `host = NAME, ONION` (one line changed).
`docker restart smp-server` at 10:26:35 local (09:26:35 UTC); no pull, image unchanged,
no other container touched. The server stopped on the signal in 0.6 s (17 messages saved)
and answered TLS on 5223 again after 0.9 s. It prints its address with both hosts; the
fingerprint file and the printed fingerprint are unchanged; queues 833 before (created
minus deleted) and 833 after (the compacted store log). The container's start script also
removed its oldest backups (from 2026-10-13), as it does on every start.

| Check after the restart | Result |
| --- | --- |
| PC to the onion host, TLS | PASS 10:27:01, 2.27 s, same CA fingerprint |
| PC to the public name through an exit, TLS | **FAIL** 10:28:32: no TCP connection in 28 s (one exit connection, no retry); the exit path to the home relay is still blocked as in #094. Not a Tor check: one direct TLS connection from the PC at 10:28:43 reached `smp/1` with the same fingerprint in 73 ms. |
| Board reconnects by itself | PASS: connection lost 10:26:35, reconnect 10:26:36, onion stream open 10:26:37, "Relay connected" 10:26:55 (20 s, all queues subscribed again) |
| One exchange with H and I (run `adv1x`, no reset) | PASS: 2 of 2 each way once, receipts both ways, `tt count` direct 0 |

Undo: copy `/root/smp-server.ini.before-095` back to `/opt/simplex-smp/config/smp-server.ini`
and `docker restart smp-server` (relay down about 1 s). Advertising the onion host changes
only the address the server prints at start and on its info page (the ini: "Host is only
used to print server address on start"); queues, keys and existing contacts are unchanged,
and clients reach the onion host only when their own address for the relay lists it.

**Flash and budget.** `run092.py install` only (partition table and app, all checks passed:
`nvs_keep`, `phy_init`, core NVS unchanged); no erase. Image d6h: app `fc9ebfcaâ€¦`, elf
`73984fa5â€¦`, 5,260,464 B. Board bootstraps: 3 in #095 (install, c2h1, soakh1; `adv1x` did
not reset), 19 of 30 used, 11 left. No eFuse, Secure Boot or flash encryption change; COM14
not opened; transport API v1 unchanged.

**Open.** The public name through Tor exits (provider scrubbing, #094); the 4 messages in
A's outbox; contacts A and B over the onion address would need their relay address to list
the onion host.
