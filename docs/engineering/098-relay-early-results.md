# #098 results: Tor ready to relay online

Assignment: [#098](098-relay-early.md). COM8, core b329744 read only, Arti 2.9.0 lab with
[`lab098.patch`](../../experiments/arti-p4-desk/lab/lab098.patch). Runs:
[`evidence/runs-098.json`](../../experiments/arti-p4-desk/evidence/runs-098.json). 5 of the 6
granted bootstraps (ledger 31): t98a, t98b1, t98b2 (intermediate images), **t98c1, t98c2 (final
image r98c)**; #097's t97b1 and t97b2 for comparison.

**Step 0**: PR #16 merged with merge commit `d73f4064` (parents `f0d778c8`, main before, and
`ae7d00c5`, the PR head).

**A correction first.** The core's log lines carry its log clock, which counts from the CPU reset
and runs 2.07 to 2.10 s ahead of the esp_timer time of all other rows (the app now prints both
clocks at boot). #097 mixed the two: the core did not start 2.7 to 3.6 s after Tor ready but
0.8 and 1.5 s after (t97b1, t97b2). A dated note is in the #097 results. Times below are on one
time line (seconds since the app started; ROM and bootloader take about 2.1 s more).

## Changes and savings

| # | Change | Result |
| --- | --- | --- |
| 1 | Core started on the status READY event | **Not built (FAIL against the assignment).** The core re-checks a transport that was not ready after 1 s and sleeps up to 1 s on its queue; the only public call that wakes it (`smp_request_load_history`) also marks a chat read, and waking would not end the 1 s re-check. Measured start after Tor ready: 0.3 to 1.3 s (#098), 0.8 and 1.5 s (#097). A core change (wake on a transport status change, reset that timer) would save these 0.3 to 1.5 s, not 3 s. |
| 2 | Onion connection warmed up by the Tor side | Built. At READY the Tor side opens one stream to the home relay with exactly the isolation the core uses (keyHash, MAIN, no slot) and closes it; Arti keeps that rendezvous circuit for that isolation. Every run shows the core's stream in the same isolation group as the warm-up and opened within 0.5 s of it: the core joins the connection the warm-up started 0.3 to 1.3 s earlier. Saving: that head start (0.3 to 1.3 s). **INCONCLUSIVE beyond it**: the onion connection itself took 4.9 to 21 s, depending on the network. |
| 3 | Consensus SHA3 on a second thread during the parse | Built. Parse with SHA3 2.6 s instead of 6.3 to 11.2 s; the boot-time load ends at 4.0 s instead of 13.2 s, so Arti no longer waits for it. Host test: same digests as the cache path for both test consensuses and the #084 vector. With the thread priorities below, **Tor ready 19.2/19.5 s to 15.1/15.8 s (-4 s)**. |
| 3b | Thread priorities | Consensus thread at the main task's priority; microdescriptor thread at idle until the clock is accepted, then at the main task's priority. Raised when the consensus was parsed (t98b) it slowed the clock's probe by 2 s; raised at the clock (t98c) it slows the certificate check (4.0 and 4.8 s instead of 1.5 s): the CPU is the limit from the clock to Tor ready. |
| 4 | Phase while the device waits for the stored directory | Fixed: `dir_stored` from the clock's acceptance (new internal state, mapped to the existing phase; no API change). |

## Timing (seconds since the app started)

| Phase entered / step | #097 b1 | #097 b2 | t98a | t98b1 | t98b2 | **t98c1** | **t98c2** |
| --- | --- | --- | --- | --- | --- | --- | --- |
| net_dhcp | 2.9 | 3.0 | 2.9 | 2.9 | 2.9 | 2.9 | 2.9 |
| clock | 4.5 | 4.6 | 4.6 | 4.7 | 4.7 | 4.6 | 4.6 |
| dir_stored (clock accepted) | 13.3 | 13.3 | 6.1 | 8.2 | 8.4 | 6.0 | 6.1 |
| dir_certs | 14.8 | 14.8 | 7.7 | 10.6 | 10.8 | 10.4 | 11.1 |
| dir_microdescs | 17.6 | 17.6 | 15.2 | 13.5 | 13.6 | 13.3 | 14.0 |
| first_circuit | 19.0 | 19.0 | 16.9 | 14.9 | 15.0 | 14.7 | 15.7 |
| **Tor ready** | **19.2** | **19.5** | **16.8** | **15.1** | **15.1** | **15.1** | **15.8** |
| Core starts | 19.9 | 21.0 | 17.1 | 16.2 | 16.2 | 16.0 | 17.1 |
| Onion stream open (core's open took) | 41.0 (9.8 failed, 5 s pause, 4.1) | 31.8 (10.7) | 23.2 (6.1) | 23.9 (7.7) | 36.2 (20.0) | 21.3 (6.1) | 22.0 (4.9) |
| Handshake to first answer | 3.8 | 5.9 | 6.7 | 7.2 | 5.9 | 6.1 | 7.4 |
| Subscriptions (first answer to READY) | 14.8 | 18.5 | 41.2 | 18.0 | 15.1 | 20.5 | 21.9 |
| **ready** (relay online) | **59.6** | **56.2** | **71.1** | **49.1** | **57.1** | **47.9** | **51.2** |

t98a: a consensus update started while the core subscribed (phase `dir_update` at 59.5 s, the
relay online then; `ready` once the update ended); the subscriptions' round trips took 2.5 s
instead of about 1.4 s. t98a, t98b2 (and #096 c1, #097 b1 before) logged Arti's "too many
preemptive onion service circuits failed": the slow onion connections. Leak counters 0 in all
runs.

## What remains, and where

- From Tor ready to the relay online is 32 to 36 s on the final image; about 6 s are the onion
  connection, 6 to 7 s the TLS and SMP handshake through Tor, 20 to 22 s the core's
  subscriptions one round trip at a time. The last two are the core's protocol: sending the
  subscriptions pipelined, without waiting for each answer, would save most of the 20 s.
- From the clock to Tor ready (9 to 10 s) the CPU is busy with the certificate checks, the
  microdescriptors and adding them; a faster 32-bit Keccak and RSA would help, moving Tokio's
  workers off idle priority would trade against the core's own task.
