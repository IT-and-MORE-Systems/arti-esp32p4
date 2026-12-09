# Protected onion circuits and warm start on the ESP32-P4 (#082, LAB ONLY)

The #080 live Tor client, now with the protections of a standard Arti client
and a state that survives reset: the board starts Tor from flash with the same
Guards and a stored directory. [Assignment #082](../../docs/engineering/082-protected-warm-start.md),
[results #083](../../docs/engineering/083-protected-warm-start-results.md).

## What changed against #080

| Area | Change |
| --- | --- |
| Protections | Arti features `vanguards` (vanguards-lite, the Arti default for onion circuits) and `compression` (deflate, zstd and xz directory downloads) on the board client. #080 compiled `VanguardMode` to `Disabled`. |
| Guard state | `arti-client` feature `lab-durable`: the `DurableStateMgr` (one NVS blob per object on the `tor_state` partition, 32 KiB per object, 64 KiB in all). `GuardMgr` commits a new or changed Guard sample before it uses it (urgent write); other state is written at most every 30 min. A load or commit error fails closed: no circuit is built on unsaved Guards. |
| Directory | `tor-dirmgr` `lab_snapshot`: the RAM store exports the consensus, authority certificates and microdescriptors it holds and preloads them at start. Arti then validates them as it validates any cached document (signatures, lifetimes). `dirflash.rs` keeps two 8 MiB slots on `tor_dir`, deflate level 4, CRC per slot, header written last; a load tries the newest valid slot, then the other one. A clock floor (the newest `valid-after` seen) is kept with the state: a wall clock behind it is refused. |
| Flash owner | `flash_owner.c`: one task performs every NVS commit and `tor_dir` write, so Tor tasks never block on the flash. It logs `SG82 FLASH` begin/end rows. |
| Link | While the station has no IP, a relay connect waits up to 60 s for the link and then fails with `NetworkUnreachable`, so Arti's own retry and backoff do not spin against a dead interface; waiting connects proceed when the link returns. |
| Memory | C code linked into the Tor archive (`objcopy --redefine-sym malloc=tor_c_malloc …`), Hosted RX copies and lwIP buffers allocate from PSRAM. DMA TX buffers, task control blocks and the FreeRTOS tasks stay internal. The directory load runs on its own PSRAM-stack thread. |
| Image | 32 MiB partition table: factory 8 MiB, `tor_state` 256 KiB, `tor_dir` 16 MiB. `nvs` and `phy_init` unchanged. Hot crates (crypto, netdoc, consensus diff, dirmgr, miniz_oxide) at opt-level 3, the rest at `s`. |

## Build

Inputs as for [arti-p4-bootstrap](../arti-p4-bootstrap/README.md): a verified
#049 checkout and a #078 lab.

```powershell
python -B prepare.py D:/p48 D:/n78 D:/t82
powershell -File D:/t82/build-tor.ps1 -Lab D:/t82 -Profile torwnd   # 32 KiB TCP window (final image)
```

`warm.patch` is the complete diff of the lab against the #080 lab.

Host twin with the same client code and storage format (files instead of flash):

```powershell
cargo run --release -p p4-tor --features host,durable --bin host-warm -- WORKDIR cold streams
cargo run --release -p p4-tor --features host,durable --bin host-warm -- WORKDIR warm streams hold=150
```

## COM8

`run082.py PRIVATE install|erase|run …` with `board082.py` (backup of nvs,
phy_init and the old Guard fixture, protected-region checks after every step).
The private folder holds the attempt ledger (at most 40 board bootstraps, at
least 60 s apart), the raw UART captures and the credentials.

`summarize082.py PRIVATE evidence/runs-082.json` writes the public summary:
numbers, fixed names and error categories only; Guard fingerprints are compared
privately and published as match / no match. `privacy082.py` runs before every
push.

## #084: directory updates that fit

[Assignment #084](../../docs/engineering/084-directory-updates-that-fit.md),
[results #085](../../docs/engineering/085-directory-updates-results.md). `warm084.patch` is
the complete diff of the lab against the #082 lab state (`prepare.py` applies it after
`warm.patch`).

| Area | Change |
| --- | --- |
| Consensus diffs | `ConsensusMeta::from_parsed_text` hashes the signed part through `directory-signature ` (with the trailing space), as dir-spec and `tor-consdiff` define it. Arti hashed up to the newline before the token, so a cache never found the base and always sent the full consensus. Two tests with fixed vectors fail on the old code. [`upstream/`](upstream/) holds the minimal patch and a draft report (not submitted). |
| Directory store | Documents are locators (slot, offset, length) into flash after a committed snapshot; only the index stays in PSRAM. Microdescriptors are read in flash order (Arti asks for them in chunks of 256 in hash order, so the store sorts the request first) and merged into 64 KiB reads. The consensus is inflated from flash only as a diff base or at load, and its digest must match the metadata in use. Flash format `SGTDIR03` (legacy `SGTDIR02` and `SGDIRC1` still load and migrate once). |
| Downloads | A response is read in 64 KiB pieces and then moved to one exactly sized block, so a full consensus needs no doubling buffer. An out-of-memory result is a retryable error. The board asks for deflate only (xz and zstd dictionaries need up to 16 MiB). |
| Flash owner | Reads and writes into PSRAM go in 2 KiB pieces (no 16 KiB bounce buffer). |
| Lab switches | `force_full_update` makes the next update a full download (E2). An update watcher writes one `update` row per update. `esp_reset_reason` is printed at every boot. A failed stream is tried once more by the application (the first failure is kept as `stream_first_failure`). |
| Host twin | `host-warm` reports flash reads; `--features profile` builds it with a dhat heap profile for [`heap_by_type.py`](heap_by_type.py). |

`run084.py` (idf 6.1 Python, esptool 5.x) replaces `run082.py`: at most 30 board
bootstraps, at least 60 s apart, every boot's reset reason recorded, and a serial
loss is reopened by the runner itself without touching DTR or RTS. `summarize084.py PRIVATE
evidence/runs-084.json` writes the public summary; `privacy082.py` still runs before every push.
