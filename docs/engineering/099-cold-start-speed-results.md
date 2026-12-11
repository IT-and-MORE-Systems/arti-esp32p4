# #099 results: the cold start, profiled and cut

Assignment: [#099](099-cold-start-speed.md). COM8, core b329744 read only, Arti 2.9.0 lab with
[`lab099.patch`](../../experiments/arti-p4-desk/lab/lab099.patch). Runs:
[`evidence/runs-099.json`](../../experiments/arti-p4-desk/evidence/runs-099.json). 6 of the 6
granted bootstraps (ledger 37): t99pw, t99pc (profile image p99a, probes only); t99ow, t99oc1,
t99oc2, t99oc3 (final image o99a). Cold starts through `torcolddir` only; tor_state and tor_dir
stay.

**Step 0**: PR #17 merged with merge commit `f1032a60` (parents `d73f4064`, main before, and
`44dc0a4b`, the PR head).

**Tor ready on a cold start: 56.9 s (current main) to 42.4 and 41.7 s (#096: 70.4 s). PASS.**
Relay online: 83.6 s to 72.0 and 66.2 s (#096: 130.5 s). One more cold start (t99oc2) FAILED:
see below. Every check stays; the directory requests are unchanged (no line that builds a
request or its headers is in the patch).

## 1. Profile of a cold start on current main (t99pc; seconds since the app started)

| Part | Time | Detail |
| --- | --- | --- |
| Clock accepted (guards, clock probe) | 5.5 | before the directory |
| Consensus: circuit and stream | 1.1 | 6.1 to 7.2 |
| Consensus: to the response headers | 0.35 | |
| Consensus: body | 9.5 | 752 KB on the wire (x-tor-lzma), 79 KB/s |
| Consensus: LZMA decoding, after the body | 3.1 | to 3.56 MB |
| Consensus: parse 4.6, SHA3 3.1 (one after the other) | 7.7 | then valid at 24.8 |
| Certificates: download 0.4, check 1.4 (9, RSA on the engine) | 1.9 | |
| Idle for the network: building the partial directory | 2.2 | 26.7 to 28.8 (CPU) |
| Microdescriptors: 20 requests of 500, 4 at a time, one round | 15.0 | 1.11 MB zstd to 4.70 MB; headers median 1.8 s (1.1 to 3.3), body median 1.0 s; decoding 0.9 s in all |
| Microdescriptors applied after the last response: parse 6.0, SHA-256 2.0, store 0.5, add 4.2 | 11.8 | 44.0 to 55.8; nothing applied before the round ended |
| Usable directory to Tor ready | 1.1 | 56.9 |

The number of distinct caches is INCONCLUSIVE: the probes record no circuit identity (by
design); requests go over Arti's one-hop directory circuits as in stock Arti.

## 2. and 3. Changes, every check kept (savings on the cold start's critical path)

| Change | Saving |
| --- | --- |
| **Microdescriptors applied as they arrive** (lab switch): the requests run in a task of their own with the same `buffer_unordered(4)`, so they start exactly when Arti starts them; each response is applied with Arti's own code (parse and SHA-256 on a blocking thread, the SHA-256 on the engine), the directory changes after each as after a round, a usable directory reported at once. Usable after 17 of 20 responses | CPU after the last response 11.8 s to 1.2 and 1.8 s: **about -10 s** |
| **LZMA decoded while the consensus arrives**: the same read loop (timeout, size limit) passes each chunk to a decoder thread at idle priority; same decoder, limit and errors; host test against the one-shot decoder (any chunk size, damaged stream, over the limit) | -3.1 s |
| **Consensus SHA3 alongside its parse** (#098's function, now for downloads) | 7.7 s to 4.6 s: -3.1 s |
| **TCP window 65,535** (was 32,768; no window scaling, so no new option in the SYN, only the advertised value; mailbox 64) | consensus body 9.5 s to 6.5 and 6.1 s (116 and 123 KB/s): about -3 s, **INCONCLUSIVE** (one sample before, network varies); the microdescriptor downloads were not faster (15.0 s to 17.2 and 16.6 s) |

Memory: lowest free PSRAM 7.4 and 8.1 MB (7.9 MB before), lowest free internal RAM 126 and
189 KB (172 KB before).

## 4. Timing (seconds since the app started)

| Phase entered | #096 cold | t99pc cold (main) | **t99oc1 cold** | t99oc2 cold | **t99oc3 cold** | **t99ow warm** | #098 warm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| clock | 9.7 | 4.5 | 4.6 | 4.6 | 4.6 | 4.5 | 4.6 |
| dir_consensus / dir_stored | 10.8 | 6.1 | 6.1 | 40.4 | 6.1 | 6.0 | 6.0 / 6.1 |
| dir_certs | 30.2 | 24.9 | 18.7 | 52.9 | 18.4 | 11.0 | 10.4 / 11.1 |
| dir_microdescs | 35.9 | 29.2 | 22.9 | 56.9 | 22.3 | 13.8 | 13.3 / 14.0 |
| first_circuit | 70.4 | 56.6 | 42.3 | 76.8 | 41.6 | 15.3 | 14.7 / 15.7 |
| **Tor ready** | 70.4 | **56.9** | **42.4** | (76.6) | **41.7** | **15.3** | 15.1 / 15.8 |
| relay_connect | 71.2 | 57.5 | 43.3 | - | 42.5 | 18.4 | 16.6 / 17.4 |
| Onion stream open (took) | | 63.0 (4.9) | 47.2 (4.5) | - | 46.4 (4.3) | 23.2 (6.2) | |
| **ready** (relay online) | 130.5 | **83.6** | **72.0** | **blocked** | **66.2** | **48.1** | 47.9 / 51.2 |

The warm start shows no regression. Leak counters 0 in all runs.

**FAIL (t99oc2), kept as is.** The clock took 35.7 s (two probe rounds failed: 2 of 3
relays authenticated). Then the cache served a consensus whose valid-after was 3600 s below the
stored floor; the #090 check refused it ("replayed or stale"), Tor stayed blocked, and Arti
fetched no newer consensus within the 15 minutes. The check worked as designed; the device was
not usable. Not caused by #099 (the consensus round and its request are unchanged). A follow-up
could ask another cache for a newer consensus when this check refuses one.

Seen in passing: on the lab cold start the phase shows `guards_load` for 0.5 s while the
discarded preload is joined (it should show `dir_consensus`); not changed (no bootstrap left).

## Not built, and why

- **More than 4 parallel microdescriptor requests, or smaller requests**: a cache would see more
  concurrent requests than stock Arti makes with its defaults; 4 and 500 stay.
- **A window above 64 KiB**: needs window scaling, a new TCP option in every SYN.
- **Microdescriptor requests before the certificates are checked**: would act on an unverified
  consensus.
- **Parsing the consensus while it arrives**: Arti's parser needs the whole text; a streaming
  parser would be a new parser, not a lab change.
- **Not built for lack of bootstraps, keeping every check**: starting the parse and hash of the
  next microdescriptor response while the previous one is added (most of the last 1.2 to 1.8 s),
  and moving the 2.2 s build of the partial directory off the executor.
