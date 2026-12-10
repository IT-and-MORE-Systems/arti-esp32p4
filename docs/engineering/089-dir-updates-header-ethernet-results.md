# Engineering Communication #089: Smaller directory updates, the standard request header, Tor over Ethernet

**4-hour Ethernet soak passes with a peak of at most 15 MB: YES.** d-soak1 ran 4 h 1 min from a warm start on the final image (`e1`, app SHA-256 `31ab03872d40a3c7…`), with Ethernet as the only uplink and Wi-Fi off. Three directory updates, all diffs in `x-tor-lzma`, all succeeded, with Tor heap peaks of **14.66, 14.49 and 14.50 MB** (#087: 20.2–20.5 MB). 50 of 50 streams passed (exit and onion alternating every 5 min); one exit stream failed first (CONNRESET from the exit) and passed on the single retry. The run had one cable pull, one boot, no panic and no failed allocation. Every connect went to a relay in the consensus, with 0 DNS and 0 UDP besides DHCP. Board bootstraps: 6 of 30. Cable pulls: 2 of 2. No failure repeated a cause.

## 1. Directory updates (A, B3)

Evidence: `experiments/arti-p4-eth/evidence/runs-088.json`. Tor heap is Arti's allocator counter, read at stage marks inside the update: "before" at the request, "peak" the highest after it, "after" once the snapshot is saved. Free PSRAM was sampled every second; the low-water mark of the whole soak was 13.11 MB, in the first update.

| Update | Kind, encoding | Wire → text | Tor heap before → peak → after | Lowest free PSRAM | Largest block before → after | Request to complete |
|---|---|---|---|---|---|---|
| soak, 55 min | diff, x-tor-lzma | 9,457 → 30,891 B | 7.84 → **14.66** → 7.82 MB | 14.39 MB | 11.53 → 17.30 MB | 29.6 s |
| soak, 2 h 51 | diff, x-tor-lzma | 15,548 → 51,567 B | 7.68 → **14.49** → 7.71 MB | 14.25 MB | 13.89 → 14.16 MB | 30.7 s |
| soak, 3 h 58 | diff, x-tor-lzma | 10,649 → 28,550 B | 7.64 → **14.50** → 7.67 MB | 14.20 MB | 10.49 → 19.40 MB | 30.2 s |
| c3-dirfull1, empty directory | full, x-tor-lzma | 755,535 → 3,576,040 B | 0.13 → 16.76 → 8.33 MB (save peak 17.98) | 10.35 MB | 27.79 → 10.22 MB | 52.9 s |

Update 1 by stage (MB): request 7.84, diff applied 11.49, parsed 12.84 (peak 13.61), verified 12.87, **partial netdir 14.20 (peak 14.66)**, old netdir replaced 11.46, saved 7.86. The diff took 12.4 s (the old text is inflated from flash as it streams past) and the parse 12.2 s. The snapshot is now saved right after an update, not 600 s later: 6.24–6.30 MB written in 63–65 s, Tor heap 12.02–12.13 → 12.74–12.88 → 7.67–7.86 MB. Between updates the heap is 7.5–7.9 MB (#087: 14.0 before a save, 10.5 after).

Each step was proven first on the host twin (x86_64, the same 57,546 B diff each time, `evidence/twin-088.json`), then on the board (4-byte pointers, hence lower):

| Twin step | Settled | Update peak | Save at once (peak) |
|---|---|---|---|
| a0: #087 state | 12.18 MB | 22.68 MB | 17.57 MB |
| a1: the diff applied while the old text streams past (old text 3.56 MB gone), no reversed line buffer (1.41 MB), the store keeps the downloaded text instead of a copy (3.56 MB), parsed vectors without slack | 10.68 MB | 18.26 MB | 16.07 MB |
| a2: + the legacy TAP onion key of each microdescriptor dropped after parsing, as Arti's other microdescriptor parser does | 9.41 MB | 16.99 MB | 14.81 MB |
| a3: + one-shot decoders | 9.41 MB | 16.99 MB | 14.81 MB |

The streamed diff runs the checks of `apply_diff` plus `check_digest`: header, base digest, command order, every line number, size rule and result digest. On 3,000 random edit scripts, Arti's test data and one real 3.56 MB consensus diff, it gives the same text, or an error, exactly when Arti's path does. The signature, certificate and lifetime checks of the new consensus are untouched.

**Decoder memory (B3).**
- Diff, `x-tor-lzma`: 41–83 ms. The Tor heap rose 62–93 KB, covering the output and the LZMA state, since the dictionary is the output itself. No C heap was used.
- Full consensus, `x-tor-lzma`: 3.1 s. The Tor heap went 1.07 → 4.86 → 4.64 MB, only 0.22 MB beyond the text it produces (#087: liblzma 8.42 MB, streaming lzma-rs 4.2 MB).
- Microdescriptors, `x-zstd`: ≤ 35 ms, with 96 KB of C heap for one `ZSTD_DCtx` and 74–549 KB of Tor heap for a moment during updates.
- No decode failed. On the twin, one byte over the object size limit gives `ResponseTooLong` for both decoders, and Arti asks the next cache.

## 2. Accept-Encoding: header proof (B1, B2)

Both builds log the header line as sent, in hex, from `tor-dirclient` `util::encode_request`. That one `tracing` line is the only change to stock arti 2.9.0 (tag `arti-v2.9.0`, `1feb307`), which ran on the PC once fresh and once warm with an onion fetch. The board side is every request of every run. The proof is `evidence/header-proof-088.json`.

| Request | Other headers | Stock run | Board requests | Accept-Encoding bytes |
|---|---|---|---|---|
| Consensus diff `/tor/status-vote/current` | if-modified-since, x-or-diff-from-consensus | warm | 3 | identical |
| Full consensus `/tor/status-vote/current` | if-modified-since | fresh | 2 | identical |
| Authority certificates `/tor/keys/fp-sk` | | fresh | 2 | identical |
| Microdescriptors `/tor/micro/d` | | both | 43 | identical |
| Onion-service descriptor `/tor/hs/3` (anonymized) | | warm | 6 | identical |

Direct requests: `accept-encoding: deflate, identity, x-tor-lzma, x-zstd`. Anonymized: `accept-encoding: deflate, identity`. xz and zstd bodies are read whole, within the object size limit, and decoded in one shot into the response buffer. Anything too long, broken or not allocatable fails like a failed download (B2). liblzma is no longer linked.

## 3. Ethernet (C)

| | Result |
|---|---|
| Uplink, Wi-Fi off (C1) | IP101 over RMII, ESP-IDF 6.1.1 generic 802.3 PHY driver. The ELF has no `esp_wifi`/`esp_hosted` symbol (runner check). The ESP32-C6 was held in reset (GPIO54 low, read back 0) in every run. Link after 4.8–5.1 s, address 1.0–1.3 s later |
| Starts, streams (C2) | Cold start with new Guards: ready 52.8 s (#084 on Wi-Fi: 53.4–55.4 s). Empty directory, Guards kept: 54.6 s. Warm: 35.0–35.6 s; c2-warm2 loaded the slot written by the new immediate save. Exit and onion streams passed in every run |
| Connects (C3, as #086 D4) | 2–8 TCP connects per run to 2–5 targets, each a relay in the consensus (cold: 4 relays and 1 fallback directory); 0 DNS, 0 resolver calls, 0 UDP besides DHCP |
| DHCP fields (C3) | Discover: op, htype, hlen, xid, chaddr, cookie; options 53, 57, 55. Request: same fields; options 53, 57, 50, 54, 55. Release on link loss: also ciaddr; options 53, 54. No hostname (12), FQDN (81), vendor class (60) or client id (61) |
| Cable pull (C4) | Twice (c4-pull1, d-soak1). The loss was seen at once. The cable was out 42 s (30 s counted, plus the time to plug it back in). The address returned 1.0 s after plug-in and the Tor link 0.1–0.2 s later. A stream started during the outage completed 2.6 s after the address returned; every later stream passed |

## 4. Open

- **Margin 0.34 MB.** The peak is the new partial netdir (+1.3 MB), built while the old netdir, the new text (3.5 MB) and the new parsed consensus are all held. Candidate: once the new text is verified and written to flash, keep it only there.
- **Cold start 17.98 MB** (#084: 18.9–19.0 MB), during the save right after bootstrap; lowest free PSRAM 10.29 MB. Cold starts are outside the 15 MB goal.
- **zstd room.** Tor's frames carry no content size, so the room comes from `ZSTD_decompressBound`, which counts 128 KiB per block: 3.80 MB for a 3.56 MB consensus, but 4.10 MB for one 241 KB microdescriptor response during the c3 bootstrap. Candidate: reserve 8× the compressed size first, and the bound only if zstd says the room is too small.
- **deflate.** A full consensus sent as `deflate` is still joined from 64 KiB pieces, about 2× the text for a moment. It did not occur here, because the caches answered `x-tor-lzma`.
- **CPU.** The 12.4 s diff runs on the executor thread. Streams passed, but the 1 s update watcher ran late, so this report uses the stage marks. Candidate: a blocking task.
- **Twin a1** bundles three candidates, attributed by stage mark rather than in three runs.

## 5. Flash method

`run088.py install` (`board088.py`, esptool 5.7.0 from the ESP-IDF 6.1 Python environment) writes only the partition table (0x8000) and the app (0x10000): a normal app flash, no chip erase. Before and after every step the runner checks the chip (ESP32-P4 v1.3), the private base MAC and the 32 MiB flash. It also checks that `nvs_keep` (0x9000), `phy_init` (0xf000) and the core's NVS (0x1850000) equal the private backups. All checks passed. `tor_state` and `tor_dir` were erased only for c2-cold1, and `tor_dir` alone for c3-dirfull1; the #086 Guard state is backed up privately. One erase started with the wrong Python (esptool 4.8.1) stopped before any flash access and was repeated. No eFuse, Secure Boot or flash encryption change. COM14 was never opened.

## Note (2026-12-10)

The board's chip is ESP32-P4 revision v1.3 (as read by the runner's chip check in section 5). Added on review in [#090](090-trusted-time.md).
