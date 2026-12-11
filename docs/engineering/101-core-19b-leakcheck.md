# Engineering Communication #101: Merge PR #19, core with batched SUB over Tor, and the first independent leak check from outside

Archived as received. Results: [#101 results](101-core-19b-leakcheck-results.md).

Sascha approved on 2026-12-11: merge PR #19, a bootstrap budget of 6 (ledger continues past 43; raise the runner limit), and an outside capture on his UniFi Dream Machine SE.

Step 0: merge
Mark PR #19 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Part A: core with batched SUB
1. Pin the core to SimpleGo branch feat/phone-19b-batch-sub at 2b814e1 (Phone 19b, read only; Phone chat's note: claude/phone-tor-comm-012-result.md, copy in the briefings folder). It includes Phone 18, 18s and 19 since b329744; core API v1 is unchanged. Adapt the desk app only where the build needs it; report every adaptation.
2. Measure on COM8: two warm starts and one cold start (torcolddir). Per run: Tor ready, relay connected, the core's line "SUB: subscribed m queues in X ms", relay online; compare with #100. Messages both ways and receipts per contact still exactly once (short C2).

Part B: independent leak check (outside capture)
3. Port mirroring is not available on the Dream Machine's ports, so the capture runs on the Dream Machine itself. Prepare a private file C:\Projects\SimpleGo-private\101\capture-commands.txt (never in the repo) with two PowerShell lines for Sascha, using the board's current IP address on the LAN and the Dream Machine's address:
   (a) ssh root@<dream machine> "timeout 2700 tcpdump -i br0 -s 0 -w /tmp/board101.pcap host <board ip>"  (adapt the interface if br0 is not the default network; check with `ip -br addr` in your instructions to Sascha if needed)
   (b) scp root@<dream machine>:/tmp/board101.pcap C:\Projects\SimpleGo-private\101\  followed by an ssh line that deletes /tmp/board101.pcap on the Dream Machine.
   Tell Sascha the file path and when to start (a). He types the SSH password himself; never ask for it, never store it.
4. While (a) runs: a cold start (torcolddir) and a warm start of the board, then at least 20 minutes of messaging with receipts, one cable pull (ask Sascha only if needed; his ports are PoE, so prefer the software link loss `linkloss`).
5. Analyse the capture privately with a script that prints counts only, by category: TCP to relays in the verified consensus or the built-in fallback list (count, distinct relays as a number), any TCP elsewhere, DNS (must be 0), NTP and other UDP except DHCP, DHCP, ARP, IPv6 (RA, ND, MLD, anything), multicast and broadcast (mDNS, LLMNR, SSDP, NetBIOS), anything unclassified (must be explained one by one). Compare with the board's own leak counters for the same time.
6. Name the limit in the report: the Dream Machine sees everything to and from the internet and all broadcast or multicast on the LAN, but not unicast from the board to another LAN host on the same switch.

Report #101 (two pages at most): Part A timing table and the SUB lines, Part B category table with counts, the comparison with the board's counters, the limit, FAIL and INCONCLUSIVE kept as they are.

Privacy: the raw capture, the board's and Dream Machine's addresses, relay addresses and the MAC stay in C:\Projects\SimpleGo-private\101\ only; nothing identifying in the repo, the report, commit messages, prompts or command lines shown in public files. Privacy check before every push. Budget: 6 bootstraps. Git: new branch feat/core-19b-leakcheck from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core read only. Frozen transport API v1 unchanged. Write in English.

## Change to Part B (as received)

Change to Part B: Sascha's PC logs in to the Dream Machine with `ssh root@<dream machine>` by key, no password. So you run steps 3(a) and 3(b) yourself from the PC instead of handing them to Sascha. Allowed on the Dream Machine: only `ip -br addr` to find the interface, the tcpdump capture of the board's traffic into /tmp, copying that file to C:\Projects\SimpleGo-private\101\ with scp, and deleting your own /tmp file afterwards. Nothing else: no settings, no packages, no restarts, no other files. Keep its address and the board's address out of the repo and the report as before.
