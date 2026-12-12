# #104 results: the microSD card in the desk board works; the SD store ran on the board

Assignment: [#104](104-sd-card.md). COM8, core `2b814e1` (read only), lab desk app. Runs:
[`evidence/runs-104.json`](../../experiments/arti-p4-desk/evidence/runs-104.json). 2 of the 2
granted bootstraps (ledger 60).

## Card

**Detected: yes.** Name "APPSD", SDSC, 125,829,120 bytes (120 MB), 4 bit at 20 MHz. It had no
readable FAT file system. `sdformat` (our own, FAT32, one partition, cluster size left to FatFs)
succeeded in 0.4 s: **FAT32, 1 KiB clusters, 125.3 MB free**.

**Speed** (4 MiB in 32 KiB blocks, content compared, file deleted): write 9.57 s (**0.44 MB/s**,
with fsync), read 1.38 s (**3.0 MB/s**). Slow for writing; whether this is the card or the 1 KiB
clusters was not tested.

## What was tried

- Slot wiring from the Waveshare ESP32-P4-WIFI6-POE-ETH schematic: CLK 43, CMD 44, D0-D3 39-42,
  51 k pull-ups and IO supply on LDO channel 4, card VDD from 3V3 through a P-MOSFET that GPIO45
  switches off when high (10 k pull-down: on by default). These match the code, except the SDMMC
  host slot.
- **A correction to #103:** its report said "slot 0", but the code used the IDF default, which is
  slot 1 on the P4. #104 sets slot 0 (the fixed pins). Whether #103's timeout came from the slot
  number or from no card being inserted then is **INCONCLUSIVE**.
- Image r104a: the card answered at boot (mount error `ESP_FAIL`, no timeout). `sdinfo`: 4 bit at
  20 MHz and, once, 1 bit at 400 kHz: card found both times, mount `ESP_FAIL` both times.
- r104a's `sdformat` asked for 16 KiB clusters, too large for FAT32 on 120 MB (read from
  `ff.c`; not run). r104b leaves the size to FatFs. To stay within two bootstraps, r104b held the
  start before Tor, ran `sdformat`, `sdspeed` and `sdseed` (both flash slots copied to
  `/sdcard/tor`, 6.39 MB each, 16.5 s), then `torgo sd` started Tor once.

## SD directory store on the board (closes #103's open run): PASS

| Seconds after Tor was let go | SD store (t104sdw) | #103 flash store, v4 (t103cw12) |
| --- | --- | --- |
| dir_stored | 6.1 | 6.1 |
| dir_certs | 7.7 | 11.0 |
| dir_microdescs | 13.3 | 13.9 |
| first_circuit (Tor ready) | 14.5 | 15.4 |
| Relay online | 34.9 | 34.9 |

The stored directory was read from the card (generation 34, 2.33 MB stored, read 332 ms, flash
220 ms). Tor heap at Tor ready 12.08 MB (flash: 12.05 MB). Leak counters 0. The comparison is one
run each, and t104sdw was let go 67 s after power-up: **INCONCLUSIVE** for differences of a few
seconds.

**Written and read back:** the consensus valid from 10:00 UTC was saved by Tor to the card as
generation 36 (v4, 2.33 MB, 28.3 s of which the read-back check 7.8 s; 0 bytes written to the flash
directory partition). A save to flash took 22.9 s in #103 (a cold start). Not done: a second start
from a slot Tor itself wrote on the card (no bootstrap left).

## Kept as observed

- **No save from the first two update requests** (08:18 and 09:07 UTC): every consensus request
  answered "304 Not Modified" until about 09:19 UTC, then a diff arrived. No log was running at that
  moment; the generation jumping from 34 to 36 indicates it was saved as 35.
- t104w1 (r104a, warm, flash store) took 63 s to relay online: its stored consensus was 9 h old, so
  Tor fetched a new one during the start (Tor heap peak 14.7 MB).
- State left on the board: image r104b, the card formatted with `/sdcard/tor` and the marker
  `/sdcard/tor104.go`. Normal boots use the flash store (its slot is older than the card's). A card
  without a file system or without the marker holds the start for up to 15 minutes.
