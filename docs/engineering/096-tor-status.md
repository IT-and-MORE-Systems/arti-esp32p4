# Engineering Communication #096: Merge PR #14, then a status interface for the Tor side with timed boot phases

Archived as received. Results: [#096 results](096-tor-status-results.md).

Sascha approved on 2026-12-11 11:00: merge PR #14, then start this.

Step 0: merge
Mark PR #14 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Goal
The device screens (phone 480x800, desk 1280x800) will show in detail what Tor does during the roughly one minute from power on to ready, and its state afterwards. Build the data source for that, no UI.

1. New header components/simplego_tor/include/simplego_tor_status.h (separate from the frozen transport API v1, which stays unchanged):
   - a phase enum covering power on to ready: network wait (link, DHCP), clock (relays heard, relays agreeing), guards (state loaded from flash, connecting), directory (stored copy found and its age, or fetching consensus, certificates, microdescriptors with done/total counts), first circuit, messenger relay connected, ready; plus background states: directory update, link lost, reconnecting, blocked with a reason code (clock not trusted, directory expired, guard unreachable, no network).
   - overall progress 0 to 100 derived from Arti's own bootstrap status, not invented.
   - a snapshot struct in three classes:
     PUBLIC: phase, progress, tor_ready, tor_only active, leak counters (direct opens, DNS, UDP other than DHCP), exit path state.
     UNLOCKED: relays agreeing on the clock and spread rounded to 0.1 s; consensus freshness as relative minutes rounded to 5; relays in the directory rounded to 100; usable guards as a count; open circuits and onion streams as counts; directory update progress; link type and reconnect count; uptime rounded to minutes; Tor heap rounded to 0.5 MB.
     NEVER: there is no field and no getter for guard or relay identities, fingerprints, addresses or countries, onion addresses, server names, keys, or exact timestamps of activity. Add a unit test that fails if such a field is ever added (struct size and field list check).
   - an event callback for phase changes; the snapshot must be cheap enough to poll at 10 Hz.
2. Console command `torstatus` on the lab image printing PUBLIC and UNLOCKED fields.
3. Timing on COM8: record every phase transition with its time since power on for two warm starts and one cold start. For the cold start, make Tor ignore the stored directory through a lab flag; do not delete tor_state or tor_dir. Bootstrap budget: 11 of 30 left, use at most 3.
4. Report #096 (two pages at most): the API, a phase timing table (warm and cold, seconds since power on, per phase) for the screen designers, FAIL and INCONCLUSIVE kept as they are.

Privacy: as before, nothing identifying in the repo, the report, commit messages, prompts or command lines. Privacy check before every push.

Git: new branch feat/tor-status from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core b329744 read only. Frozen transport API v1 unchanged. Normal flash through the runner only, no erase-flash. Write in English.
