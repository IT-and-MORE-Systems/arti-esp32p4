# Engineering Communication #095: Merge PR #13, give the home relay an onion address, prove it with the board

Archived as received. Results: [#095 results](095-home-relay-onion-results.md).

Sascha approved both on 2026-12-11 08:50: merge PR #13 into main, and add an
onion service for the home relay on the VPS with a Tor reload.

Step 0: merge
Mark PR #13 ready for review and merge it into main with a merge commit (as
PR #12). Report the merge commit and its two parents.

Part A: onion service for the home relay (ssh vps)
1. Read first: which Tor instance fits (tor@default, tor@sentinel or
   tor@simplex), its torrc, how the smp-server container publishes 5223, and
   whether the existing onion services belong to other relays. Copy the
   chosen torrc privately before editing (not into the repo).
2. Add one HiddenServiceDir and HiddenServicePort 5223 to the local address
   that reaches the smp-server container. Do not touch existing
   HiddenServiceDirs or their keys.
3. Apply it with a reload of that Tor instance only (systemctl reload). No
   restart of smp-server or other containers, no reboot, no package
   changes. If a reload is not enough, stop and report.
4. If the relay's advertised server address would have to change in
   smp-server's config (needs a container restart), do not change it;
   describe what would change.
5. Check: three connections through the Tor Expert Bundle on the PC to the
   new onion address on port 5223, at least 60 s apart, all with TLS
   reached.

Part B: the board on the home relay's onion address
6. Image with the home relay set to its onion address (same mechanism as the
   onion relay in #094; exit path off from the build).
7. C2 with two new contacts on the home relay (board joins one, board
   invites the other), then a 1-hour soak over Ethernet, same rules as #094.
   Contacts A and B and the outbox of A stay as they are.
8. Bootstrap budget: 14 of 30 left. Normal flash through the runner only, no
   erase-flash.

Report #095 (one page if possible): the merge, what changed on the VPS and
how to undo it, the three PC checks, the board results with exact numbers,
FAIL and INCONCLUSIVE kept as they are.

Privacy: the home relay's new onion address, the server's address, client
and exit addresses and all keys stay out of the repo, the report, commit
messages, prompts and command lines. Give Sascha the onion address in a
private local file outside the repo and name only its path. Privacy check
before every push.

Git: new branch feat/home-relay-onion from the new main, Conventional
Commits split by module, push allowed, draft PR. main is touched only by
the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash
encryption changes. Core b329744 read only. Frozen transport API v1
unchanged. Write in English.

## Answer to the existing onion service (2026-12-11)

Keep the existing onion service in tor@simplex, do not create a second one, and
leave the VPS unchanged. Single-hop mode is acceptable here because the relay's
public address is known anyway. Do not change smp-server.ini now. In the report,
describe what advertising the onion host in the ini would change and that it
needs a container restart; Sascha decides that separately. Finish the 1-hour
soak, then the report #095 and the draft PR as planned.

## Addendum (2026-12-11 09:36): advertise the home relay's onion address

Sascha approved on 2026-12-11 09:36 to advertise the home relay's onion address.

After the 1-hour soak has ended (not during it):
1. Copy smp-server.ini privately (not into the repo), then add the existing
   onion address from tor@simplex to the host list of the home relay's
   smp-server config, after the current public host name.
2. Restart only the container smp-server with `docker restart smp-server`.
   Do not pull or recreate the image (it is tagged latest), do not touch
   sentinel-smp, xftp-server or any other container, and do not reboot.
3. Check: the server prints its address with both hosts; from the PC through
   the Tor Expert Bundle one TLS connection to the onion host and one to the
   public name succeed (fingerprint unchanged); the board reconnects by itself
   and one exchange with H and I passes.
4. Note the restart time and how long the relay was down. The fingerprint and
   the queues must stay the same; if anything differs, put the copied ini
   back, restart once more and report.

Keep the onion address out of the repo, the report and commit messages as
before.
