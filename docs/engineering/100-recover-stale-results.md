# #100 results: a stale consensus and a slow clock probe recover by themselves

Assignment: [#100](100-recover-stale.md). COM8, core b329744 read only, Arti 2.9.0 lab with
[`lab100.patch`](../../experiments/arti-p4-desk/lab/lab100.patch). Runs:
[`evidence/runs-100.json`](../../experiments/arti-p4-desk/evidence/runs-100.json). 6 of the 6
granted bootstraps (ledger 43): t100w, t100c1, t100c2, t100f (image r100a); t100w2, t100s
(image r100b: r100a plus the stale test switch). Cold starts through `torcolddir` (and
`torstaletest`, which is one) only; tor_state and tor_dir stay.

**Step 0**: PR #18 merged with merge commit `566567ba` (parents `f1032a60`, main before, and
`86a76319`, the PR head).

## 1. A refused stale consensus: fed back to Arti. PASS (host test and board)

The device's floor (the trusted clock's, #090) is also given to Arti's directory manager
(`lab::set_consensus_floor`). A **downloaded** consensus whose valid-after lies below it is
refused where Arti refuses one "older than requested", with the same error (`Error::Unwanted`).
Arti then does what it does for any document a cache should not have sent: it marks that cache
failed (`note_external_failure`), retires the circuit, and tries again after its consensus retry
delay (about 1 s), which picks another cache. At most 3 refusals per floor; the fourth stale
consensus is let through to the device's own check, which refuses it and reports BLOCKED
(dir expired) exactly as before #100. The floor is never lowered (a lower value is ignored), a
stored consensus is never refused here, the device's check is unchanged.

- **Host tests** (tor-dirmgr's own state tests, now buildable in the lab; 53 of 53 pass):
  `stale_consensus_refused_then_fresh_taken`: a cache serves mdconsensus2 one hour older (like
  t99oc2), then the fresh one: the first is refused (`Unwanted`, a cache failure, non-fatal,
  state unchanged), the second taken (the floor equals its valid-after).
  `stale_refusals_are_bounded`: 3 refusals, then let through; a lower floor is ignored; a cached
  consensus is not refused.
- **Host twin, real network** (cold, Arti's floor at the current time): refusals at 2.7, 6.0 and
  9.3 s, each from a different cache (indices 0, 1, 2), the fourth (cache 3) let through, ready
  after 14.8 s.
- **Board, t100s** (`torstaletest`: only Arti's floor is the accepted time, 3825 s above the
  device's floor): refusals at 19.1, 35.6 and 54.3 s, caches 0, 1, 2; each next request about
  1 s after the refusal; the fourth (cache 3) let through at 67.8 s and accepted by the device's
  own check; Tor ready 91.5 s, relay online 121.5 s. One refusal costs a whole download and
  parse (12.5 to 17.2 s per attempt): the floor is checked on the parsed lifetime.
- **INCONCLUSIVE**: no cache served a stale consensus by itself in the four normal runs.

The status showed `blocked` (Arti's own bootstrap blockage after two failed attempts) from 35.8
to 67.9 s in t100s, then left it by itself.

## 2. Clock probe: an immediate replacement. PASS

**Measured.** The warm-start probe (`probe_guards`) asks exactly the 3 stored primary Guards in
round 1; the rule needs 3 authenticated relays. In t99oc2 one Guard's handshake failed after
4.1 s, so round 1 had 2 of 3. Round 2 tried exactly the 1 missing fallback, which failed after
10.0 s; then a 20 s pause; round 3 (1 fallback) passed at 35.9 s. In the 14 runs of #097 to #099
round 1 passed in 0.5 to 1.5 s.

**Built.** In round 1, a candidate that fails, or has not answered after 3 s, gets at once a
replacement from the shuffled built-in fallback list (at most 4), instead of waiting for the
round to end. The rule is asked after every answer and decides exactly as before (at least 3
authenticated relays, strict majority within 30 s, never below the floor; the consensus check
after bootstrap unchanged). Candidates are only the stored Guards and built-in fallbacks;
fallback channels are still closed after their handshake (also when they answer after the
decision). On a normal start no extra connection is made (all answered within 0.6 s).

- **Host twin, real network**: first Guard counted as failed (not contacted): replacement at
  0 ms, accepted after 284 ms (236 ms without).
- **Board, t100f** (`torprobefail`): replacement at 0 ms, accepted after 0.80 s (1.75 s after the
  probe's origin), Tor ready 15.7 s. In t99oc2 the same shortfall cost 35.9 s.
- The 3-second hedge (a candidate that hangs) was not triggered on the board: INCONCLUSIVE.

## 3. Status phase. PASS

While the cold start's discarded preload is joined, the phase is `dir_consensus` (was
`guards_load`): t100c1 and t100c2 go `clock` 4.6, `dir_consensus` 5.6.

## Timing (seconds since the app started)

| Phase entered | #099 oc1 | #099 oc3 | **t100c1** | **t100c2** | t100s (stale test) | #099 ow | **t100w** | t100w2 | t100f (probe fail) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| clock | 4.6 | 4.6 | 4.6 | 4.7 | 4.5 | 4.5 | 4.5 | 4.6 | 4.6 |
| dir_consensus / dir_stored | 6.1 | 6.1 | 5.6 | 5.7 | 5.5 | 6.0 | 6.0 | 6.0 | 6.1 |
| dir_certs | 18.7 | 18.4 | 18.8 | 18.7 | 67.9 | 11.0 | 11.2 | 10.8 | 11.2 |
| dir_microdescs | 22.9 | 22.3 | 22.8 | 22.7 | 71.8 | 13.8 | 14.0 | 13.6 | 14.1 |
| **Tor ready** | 42.4 | 41.7 | **43.0** | **43.3** | 91.5 | 15.3 | **15.8** | 15.1 | 15.7 |
| relay_connect | 43.3 | 42.5 | 44.8 | 44.8 | 92.4 | 18.4 | 17.5 | 18.1 | 17.2 |
| **ready** (relay online) | 72.0 | 66.2 | **83.1** | **69.7** | 121.5 | 48.1 | **55.6** | 54.3 | 52.3 |

Tor ready shows no regression. The relay times vary with the onion connection and the core's
subscriptions over Tor (t100c1: first relay answer 15.3 s after the core started; t100w: the onion
stream took 14.3 s); the core is unchanged: INCONCLUSIVE as a comparison. Leak counters 0 in all
runs; no panic, no unexplained restart.

## Not built

- Checking the floor before the consensus is parsed (a scan of the preamble): it would save
  about 4.6 s per refusal, but it would read unparsed text; the refusal now uses the parser's
  lifetime.
- More parallel probe candidates on every start: an extra connection to a fallback on every boot,
  where a replacement only on trouble needs none.
