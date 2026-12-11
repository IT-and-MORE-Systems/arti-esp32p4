# #097 results: the warm start's local directory work, measured and cut

Assignment: [#097](097-warm-start-speed.md). COM8, core b329744 read only, Arti 2.9.0 lab with
[`lab097.patch`](../../experiments/arti-p4-desk/lab/lab097.patch). Runs:
[`evidence/runs-097.json`](../../experiments/arti-p4-desk/evidence/runs-097.json). 4 bootstraps
(26 of 30 used): t97p1 (profile, all software as #096), t97a (first optimised image), t97b1 and
t97b2 (final image).

**Step 0**: PR #15 merged with merge commit `f0d778c8` (parents `d8174499`, main before, and
`5e8f680c`, the PR head). **Tor ready on a warm start: 40.4 s to 19.2 and 19.5 s. PASS.**
Messenger relay READY: 69.3 s to 59.6 and 56.2 s (the rest is the relay connection, not local
work). Every check Arti makes still runs on every start.

## 1. Profile of the warm start (t97p1, seconds; timing probes `lab_prof`)

| Part | Time | Calls, bytes | Moved to / now (t97b2) |
| --- | --- | --- | --- |
| Flash: slot index read and checked | 0.33 | 1, 0.5 MB | boot thread, 0.27 |
| Consensus inflate | 0.76 | 3.6 MB | boot thread, 0.64 |
| SHA3-256 of the consensus (store key and check), **twice** | 8.92 | 2 x 3.6 MB | once, boot thread |
| Consensus parse (without its hashes) | 5.52 | 1 | boot thread |
| SHA-256 of the signed part (signature digest) | 1.29 | 3.6 MB | SHA engine, 0.07 |
| RSA checks: 9 certificates, consensus signatures | 2.47 | 30 (1024 to 3072 bit) | RSA engine, 1.43 |
| ed25519 (channel certificates, not directory work) | 0.10 | 6 | unchanged |
| Microdescriptor texts read from flash | 1.48 | 39 x 256, 4.7 MB | other core |
| Microdescriptor parse | 6.16 | 9,919 | other core |
| Microdescriptor SHA-256 | 2.02 | 9,919 | other core, SHA engine |
| Microdescriptors added to the directory | 3.19 | 39 batches | one batch, 2.02 |
| Arti's load from the cache, total | 28.40 | | **4.37** |

Before the profile the 5.15 s flash load ran before the clock; Arti's 28.4 s after it.

## 2. Crypto engines (SHA, RSA), behind tor-llcrypto's functions

`lab_hw` routes SHA-1/SHA-256 (`sha256`, `digest_parts`) and `pk::rsa::PublicKey::verify` to
ESP-IDF's PSA API (SHA engine, big number accelerator); errors fall back to software.
Known answers (`lab_hw_kat.rs`): NIST SHA-1/SHA-256 vectors, a counting pattern at 16 lengths up
to 1 MB in three part splits, and 30 RSA cases (1024, 2048, 3072 bit: valid, signature bit
flipped, digest bit flipped, digest short, signature long). **Host: software gives every
answer (PASS). Board: 150 of 150 through the engines (PASS, t97a `torhw`).** At every boot a
short set (132 vectors, 0.86 s, idle priority) runs before the engines are turned on.
Board timing (us, software / engine): SHA-256 64 B 41/66, 256 B 75/74, 512 B 120/80,
4 KiB 769/141, 64 KiB 11818/926; RSA 1024 8278/3605, 2048 29065/15760, 3072 63428/41063.
So SHA from 256 bytes on the engine, RSA always. **ed25519: 0 s of the directory work** (no
hardware; 6 checks, 0.10 to 0.17 s, belong to channel handshakes).

## 3. Other gains, every check kept (saving on the warm start's critical path)

- **Load at boot** (`sgtor_lab_preload`): the flash owner starts first; index, inflate and the
  consensus parse run on a thread from 1.0 s, at idle priority, while Ethernet, DHCP and the
  core come up. The session waits only for the clock floor (from the checked index); Arti's
  store is handed the snapshot before its first cache read. Clock at 4.5 s instead of 9.5 s.
- **Consensus parsed ahead** by Arti's own function; the cache path takes that result for the
  same buffer, then checks certificates, signatures and lifetime as before (−11.3 s in Arti).
  SHA3 computed once, by that parse; the index check uses it (−4.5 s CPU).
- **Microdescriptors parsed and hashed ahead** on another thread; the cache path takes only
  digests the validated consensus lists (its own condition) and adds them in one batch.
- **Overlap**: certificates need the clock (validity) and microdescriptors need the validated
  consensus, so neither check can move before them; their parsing can and does.
- Result: Arti's load 28.4 s to 4.4 s; the session waits 6.9 s for the boot thread (6.3 to 13.2 s).

**Incident, kept as is**: t97a ran the boot thread above the app's main task, so Ethernet came
up at 14.1 s (2.9 s otherwise) and Tor ready was 23.2 s. Fixed in o97b (idle priority, short
boot check).

## 4. Earlier messenger start (measured; core unchanged)

**Correction (2026-12-11, #098):** the core's times below (reconnect start, relay answers) are
its log clock, which counts from the CPU reset and runs 2.07 to 2.10 s ahead of the esp_timer
time of every other row here. On one time line the core starts 0.6 to 1.5 s after Tor ready,
not 2.7 to 3.6 s; the first answers are 2.1 s earlier. See [#098](098-relay-early-results.md).

| ms since boot | t97p1 | t97b1 | t97b2 |
| --- | --- | --- | --- |
| Tor ready (streams can open) | 40.4 | 19.2 | 19.5 |
| First multi-hop circuit | 42.4 | 19.9 | 19.9 |
| Core starts to reconnect | 43.1 | 22.0 | 23.1 |
| Onion stream open (took) | 52.1 (9.0) | 36.9+4.1 (first try failed after 9.8, retry after 5 s) | 33.9 (10.7) |
| First relay answer / last before READY | 56.4 / 63.9 | 46.9 / 54.2 | 39.8 / 49.4 |
| READY | 69.3 | 59.6 | 56.2 |

Tor is ready before its first circuit, so the core could start at Tor ready; it starts 2.7 to
3.6 s later (its retry timer). Changes for the core or app (not made): start the reconnect on
the transport's READY instead of the timer (about −3 s); send the queue subscriptions pipelined
instead of one round trip (about 1.4 s over Tor) each (about −8 to −10 s); retry a failed onion
open at once while Tor builds new circuits (t97b1 lost 5 s). The onion connection (4 to 12 s)
is Tor's own work over the network.

## 5. New phase timing (seconds since power on; #096 warm for comparison)

| Phase entered | #096 w2 | t97p1 | t97a | **t97b1** | **t97b2** |
| --- | --- | --- | --- | --- | --- |
| net_dhcp | 3.1 | 2.9 | 14.1 | 2.9 | 3.0 |
| guards_load | 4.3 | 4.1 | 15.3 | 4.1 | 4.2 |
| clock | 9.8 | 9.5 | 15.5 | 4.5 | 4.6 |
| dir_stored | 10.9 | 10.5 | 17.0 | 13.3 | 13.3 |
| dir_certs | 25.0 | 24.3 | 18.5 | 14.8 | 14.8 |
| dir_microdescs | 39.6 | 39.0 | 21.3 | 17.6 | 17.6 |
| first_circuit | 41.0 | 40.2 | 22.8 | 19.0 | 19.0 |
| relay_connect | 42.3 | 42.4 | 24.5 | 19.9 | 19.9 |
| **ready** | **73.5** | **69.3** | **60.0** | **59.6** | **56.2** |

INCONCLUSIVE (status): from the clock's acceptance (6.3 s) to 13.3 s the phase still shows
`clock` while the device waits for the stored directory; it should show `dir_stored`. Not
changed (no bootstrap left to verify a change). Leak counters 0 in all four runs.

## Trade-offs not built (they skip or cache a check)

- Trust the stored consensus and certificates instead of re-checking their signatures
  (−1.4 s): a flash slot would become trusted, so whoever can write flash (physical access, a
  bug in the save path) could plant a directory.
- Store parsed microdescriptors and consensus in a binary form (−9 s CPU, boot thread and
  other core): the SHA-256 check of every microdescriptor against the consensus and the
  parser's checks would no longer run on start; the binary cache would be the trust anchor.
- Use the index's SHA3 instead of computing it (−2.8 to −4.9 s on the boot thread): the stored
  consensus would no longer be checked against its index.
- Next steps that keep every check (not built, no bootstrap left): the consensus SHA3 on the
  other core in parallel with the parse (estimated −2 to −3 s on the boot thread), a faster
  32-bit Keccak, the consensus thread above the microdescriptor thread.

After the runs, warnings were fixed in the lab code (documentation, one equivalent call in
`lab_hw::digest_parts`); host tests PASS again.
