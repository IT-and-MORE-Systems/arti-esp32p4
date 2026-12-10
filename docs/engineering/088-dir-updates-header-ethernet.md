# Engineering Communication #088: Smaller directory updates, the standard request header, Tor over Ethernet

Archived as received. Results: [#089](089-dir-updates-header-ethernet-results.md).

Talk to Sascha in German. Code, docs and commits in English. No em dashes.

Worktree: C:\Projects\SimpleGo\arti-esp32p4-bootstrap
Repository: IT-and-MORE-Systems/arti-esp32p4
New branch: feat/tor-dir-ethernet from fc2b930
Lab: D:/t86 or a new lab folder on D:. Board: Waveshare on COM8 only.
Never open COM14.
Read first: docs/engineering/087-smp-over-tor-results.md. Archive this text
as docs/engineering/088-dir-updates-header-ethernet.md. Report is #089.

REVIEW OF #087 (accepted)
- Results checked against the commits and evidence. The core findings went
  to the Phone chat as Engineering Communication #009. Do not change the
  core. The 1-hour messenger soak is repeated later with a fixed core.

A. DIRECTORY UPDATE PEAK
Goal: Tor heap during a diff update at most 15 MB (today 20.2 to 20.5 MB).
Work from your attribution in #087 (new consensus parsed 6.4 MB, old and
new text 3.6 MB each, diff line buffer 1.4 MB, partial netdir 2.6 MB).
Candidates: drop the old text as soon as the diff is applied, apply the
diff without the reversed line buffer, save the new text at once instead
of 600 s later. Prove each step on the PC twin first, then on the board.
Arti's checks of the new consensus stay complete and unchanged.

B. STANDARD ACCEPT-ENCODING
1. Send exactly the Accept-Encoding header that stock Arti 2.9.0 sends.
   Prove it: capture the header of a stock arti 2.9.0 on the PC and of the
   board build (from a lab log of the outgoing request, not a packet
   capture) and show they are byte-identical.
2. Decode xz with lzma-rs and zstd one-shot into the buffer that is filled
   anyway. Bound every decoder by the existing object size limit. If an
   object does not fit, fail like a failed download so the next cache is
   asked. No abort.
3. Measure on the board: decoder memory for a diff and for a full
   consensus, and the time per update.

C. TOR OVER ETHERNET
Sascha plugs a network cable from his router into the board's RJ45 port.
USB stays connected.
1. Bring up the board's Ethernet (IP101) as the only uplink. Wi-Fi stays
   off for these runs, and the report must show that it was off.
2. Cold start, warm start, exit and onion streams over Ethernet.
3. Count every connect as in #086 D4: only Tor relays, 0 DNS, 0 UDP.
   No DHCP hostname or other identifying name may be sent; report what
   the DHCP request contains (field names only, no values).
4. Cable pulled for 30 s, then back: Tor recovers, streams work again.
   Sascha pulls the cable when the runner asks him in German, at most twice.

D. SOAK
4 hours from a warm start over Ethernet with the final image, a stream
every 5 minutes alternating exit and onion, one cable pull, at least two
directory updates. Record for each update: diff or full, encoding, bytes,
Tor heap before, peak and after, lowest free PSRAM and largest block.
Pass: both updates succeed, peak at most 15 MB, no abort, no unexplained
restart, every stream passes or recovers through the single retry.

E. BOARD RUNS
At most 30 board bootstraps, at least 60 s apart. Stop and analyse after
two failures with the same cause.

LIMITS
- No weakening of Tor: path rules, Guards, vanguards-lite, padding and
  all checks stay as in Arti.
- No eFuse, Secure Boot or flash encryption changes.
- Normal app flash, no full chip erase. Keep nvs, phy_init and the core's
  NVS partition.
- No Wi-Fi names, MAC addresses, IP addresses, DHCP values, relay keys,
  Guard data or raw captures in the repository or in chat.
- No changes to SimpleGo repositories.
- Preserve failed results. Fix forward, no reverts.

GIT
Conventional Commits, split by module. Privacy check before every push.
Pushing feat/tor-dir-ethernet is approved. Do not merge anything and do
not touch main. A draft PR to main is fine.

REPORT
docs/engineering/089-dir-updates-header-ethernet-results.md, two pages at
most. Start with: does the 4-hour Ethernet soak pass with a peak of at
most 15 MB, yes or no. Then the update table, the header proof, the
Ethernet results, what is open, and the flash method used. End with a
short German summary here.
