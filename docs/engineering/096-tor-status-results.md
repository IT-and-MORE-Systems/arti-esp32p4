# #096 results: a status interface for the Tor side, with timed boot phases

Assignment: [#096](096-tor-status.md). Lab image d7t (app `2fe15008`; t96w1 ran on d7s,
app `f6e5848a`, see "Incident"), core b329744 read only, Arti 2.9.0 lab with
[`lab096.patch`](../../experiments/arti-p4-desk/lab/lab096.patch), COM8 only. Runs:
[`evidence/runs-096.json`](../../experiments/arti-p4-desk/evidence/runs-096.json).

**Step 0**: PR #14 merged with merge commit `d8174499` (parents `0e81993d`, main before,
and `7c943cb3`, the PR head). **API: PASS. Timing: PASS** (2 warm, 1 cold; 3 bootstraps,
22 of 30 used).

## The API

[`simplego_tor_status.h`](../../components/simplego_tor/include/simplego_tor_status.h),
beside the frozen transport API v1 (`sg_transport.h`, `simplego_tor.h`: unchanged).

| Function | |
| --- | --- |
| `simplego_tor_status_init()` | starts the phase task (every 100 ms) |
| `simplego_tor_status_public(&p)`, `simplego_tor_status_unlocked(&u)` | snapshots; one 72-byte copy under two short locks, any task |
| `simplego_tor_status_set_callback(cb, ctx)` | phase changes, on the phase task |
| `simplego_tor_status_link(up, type)`, `simplego_tor_status_set_net_counts(fn)` | from the device: link (the address comes with `simplego_tor_network_changed`), IP stack counters |
| `simplego_tor_phase_name(p)` | short English name for logs |

**Phases**, in the order a start passes them (a phase with nothing to do is skipped):
`NET_LINK`, `NET_DHCP`, `OFF` (address up, Tor not started yet: the core and storage
start), `GUARDS_LOAD` (Guard state and stored directory read from flash), `CLOCK`,
`GUARDS_CONNECT`, `DIR_STORED`, `DIR_CONSENSUS`, `DIR_CERTS`, `DIR_MICRODESCS`,
`FIRST_CIRCUIT` (directory usable, no multi-hop circuit built yet), `RELAY_CONNECT`
(Tor ready, the core's relay not online), `READY`. Background: `DIR_UPDATE`,
`LINK_LOST`, `RECONNECTING`, `BLOCKED` with a reason: clock not trusted, directory
expired, guard unreachable, no network, failed. Directory phases and reasons come from
Arti's `BootstrapStatus` (its text for the stage and counts, `blocked().kind()`), the
clock reasons from the clock rule's reason code, the relay state from the core
(`smp_relay_link`).

**Progress** is Arti's `as_frac()` (Arti weights channels 15 %, directory 85 %): 0 before
Arti starts, at most 99 until streams can open, then 100. It is not linear in time: on a
warm start it jumps to 100 at `DIR_MICRODESCS` (table).

**PUBLIC** (20 bytes): version, phase, progress, blocked, exit path (on, off by the
image, off after a stall, off on request), tor_ready, tor_only (core in TOR_STRICT),
leak counters: TCP connects to a target Tor never connected to, DNS lookups tried, UDP
other than DHCP. **UNLOCKED** (28 bytes): relays heard and agreeing on the clock, spread
in 0.1 s; consensus age in minutes rounded to 5; relays in the directory rounded to 100;
done/total of the directory phase (certificates exact, microdescriptors rounded to 100);
directory update percent; usable primary Guards; open general circuits; onion streams;
link type; times READY was left; uptime in minutes; Tor heap in 0.5 MB.

**NEVER**: no field or function carries identities, fingerprints, addresses, countries,
onion addresses, server names, keys or times of activity; the raw copy behind them has
none either. [`test_status_header.py`](../../components/simplego_tor/test/test_status_header.py)
(7 tests, PASS) fails on any added field or function (exact lists), a size change (20,
28, raw 72), or a name part such as `fingerprint`, `addr`, `name`, `key`, `last`, `at`;
`sg_tor_status.c` checks sizes and offsets at build time. Host tests `status_text_*`
(6, PASS; 22 of 22 in `sgtor`) pin Arti's status texts the phases are read from.

Sources added to the lab Arti (counts only): multi-hop circuits built, open general
circuits, usable primary Guards; and dropping a preloaded directory unused (cold start).

## Phase timing (seconds since the app started; ROM and bootloader not counted)

Every change prints `SG96 {"event":"phase",...}`; the board also keeps the first 48
with their times (`torphases`), so a capture that missed the reset still has them.

| Phase entered | warm t96w1 | warm t96w2 | cold t96c1 | progress at entry (w2 / c1) |
| --- | --- | --- | --- | --- |
| net_link | (not captured) | 0.1 | 0.1 | 0 / 0 |
| net_dhcp | 3.0 | 3.1 | 3.0 | 0 / 0 |
| off (core, storage) | 4.0 | 4.1 | 4.0 | 0 / 0 |
| guards_load | 4.2 | 4.3 | 4.2 | 0 / 0 |
| clock | 9.7 | 9.8 | 9.7 | 0 / 0 |
| dir_stored | 10.9 | 10.9 | - | 15 / - |
| dir_consensus | - | - | 10.8 | - / 15 |
| dir_certs | 24.8 | 25.0 | 30.2 | 45 / 36 |
| dir_microdescs | 39.2 | 39.6 | 35.9 | 100 / 45 |
| first_circuit | 40.4 | 41.0 | 70.4 | 100 / 100 |
| relay_connect | 41.6 | 42.3 | 71.2 | 100 / 100 |
| **ready** | **76.7** | **73.5** | **130.5** | 100 / 100 |

Cold = the stored directory ignored (`torcolddir`: Tor stops, the board restarts once in
software, the flag discards the preloaded directory; tor_state and tor_dir stay, the RTC
is not kept, as after power on; reset reason 3, the warm ones 1). The Guard state is
kept, so the clock comes from the stored Guards in every start (3 of 3 agreeing, about
1.0 s); `GUARDS_CONNECT` never showed: the clock probe had opened the Guard channels.

For the screen designers:
- On a warm start, `DIR_STORED` (14 s) and `DIR_CERTS` (14.5 s) are local work: Arti
  loads and checks the stored consensus with no event for 11 s, then reports its
  certificate stage while reading from flash. Show them as loading, not downloading.
- Cold, the microdescriptors take 34.5 s (`dir_microdescs` to `first_circuit`); their
  done/total counts move (UNLOCKED `phase_done`, `phase_total`).
- `RELAY_CONNECT` is long (31 s warm, 59 s cold): the onion stream to the relay opened
  9.8 s (warm) and 4.8 s (cold) after the phase began; the rest is the core subscribing
  its queues one after another, about 1.4 s per round trip over Tor. It grows with the
  number of queues.
- 60 s after READY (all three): leak counters 0/0/0, exit path off by the image,
  tor_only true; 3 relays agreeing, spread 0.1 s; consensus 95, 100 and 45 min old;
  9900 relays; 2 to 3 usable Guards; 2 to 4 open circuits; 1 onion stream; Tor heap
  7.5 to 8 MB. Before the restart, the cold run showed `RECONNECTING` then `OFF`.

## Incident, limits

- **Incident (fixed)**: d7s was linked from stale objects of `app.c` and
  `sg_tor_status.c` (`Copy-Item` keeps the source time), so it lacked `torphases`;
  t96w1's times are its live rows from 3.0 s (the runner attached after the install).
  `build-desk.ps1` now refreshes the copied files' times; d7t was rebuilt and installed for t96w2 and t96c1. The phase logic is the same in both.
- Not measured: a start with an empty Guard state (clock from fallback directories), a
  `BLOCKED` phase, `DIR_UPDATE` and `LINK_LOST` on the board (the reasons are covered
  by host tests only). The 10 Hz cost was not timed separately; the phase task itself
  reads the raw copy every 100 ms in all runs.
- Old contacts on a relay by its DNS name were refused at once (exit path off by the
  image); no TCP outside Tor.
