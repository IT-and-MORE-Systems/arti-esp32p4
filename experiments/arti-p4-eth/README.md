# Smaller directory updates, the standard request header, Tor over Ethernet (#088, LAB ONLY)

The #084 Tor client on the Waveshare ESP32-P4 with three changes:
directory updates that need less memory, the Accept-Encoding header of a stock Arti
2.9.0, and the board's RMII Ethernet as the only uplink.
[Assignment #088](../../docs/engineering/088-dir-updates-header-ethernet.md),
[results #089](../../docs/engineering/089-dir-updates-header-ethernet-results.md).

## Parts

| Path | What it is |
| --- | --- |
| `lab/lab088.patch` | The Arti lab (`D:/t82`) against its #086 state (commit "lab086 state (start of #088)", the #086 working tree of `smp086.patch`). |
| `lab/lzma-rs-lab.patch` | lzma-rs 0.3.0 (crates.io) plus `src/lab.rs`, vendored at `p4-deps/lzma-rs-0.3.0`. |
| `lab/build-eth.ps1`, `lab/export-patch.sh` | Build the Tor archive and the device image; write the two patches. |
| `device/` | The device app (ESP-IDF 6.1.1): Ethernet, Wi-Fi off, lwIP counters, the counted C allocator. |
| `run088.py`, `board088.py` | COM8 runner and flash checks. |
| `summarize088.py`, `header088.py`, `privacy088.py` | Public summary of the runs; header proof (stock Arti against the board); privacy check before every push. |
| `evidence/` | Public results: numbers, fixed names, hashes, header bytes. |

## Directory updates (A)

| Change | Where |
| --- | --- |
| Stage marks: Tor heap at each step of an update (request, response, diff base, diff applied, parsed, stored, verified, partial netdir, replaced, complete) and the peak before each | `tor-dirmgr` `lab::stage`, `p4-tor` `alloc::stage_take` |
| The diff is applied while the base streams past, line by line, from flash (inflated in 16 KiB pieces) or from the text in RAM (a second reference). No whole base text, no vector of line references. Same checks as `apply_diff` and `check_digest`: header, base digest named by the diff, command syntax and order, every line number against the document, the size rules, the result digest; the whole digest of the base read is compared with the stored metadata | `tor-consdiff` `lab_apply_diff_stream`, `Store::lab_consensus_reader`, `Backing::consensus_reader` |
| The store keeps the downloaded consensus text itself (shared `Arc`) instead of a copy | `lab::offer_text`, `RamStore::store_consensus` |
| The snapshot is written as soon as an update is complete, not up to ten minutes later | `board.rs` snapshot thread (`lab::COMPLETE`) |
| Parsed vectors lose their growth slack (`shrink_to_fit` in the `Vec` accumulator of `parse2`) | `tor-netdoc` `multiplicity.rs` |
| The legacy TAP onion key of each microdescriptor is dropped once it parsed, as Arti's other microdescriptor parser already does | `tor-dirmgr` `state.rs` |

Arti's checks of a new consensus (signatures, certificates, lifetimes, digests) are
unchanged. Host twin: `host-update WORKDIR settle=S wait=S save` starts warm from a
stored slot with updates held (`lab::HOLD`), releases the update after `settle`
seconds and prints the stage log.

```powershell
D:/t82/target-host/release/host-update.exe D:/t88/twin/RUN settle=45 wait=300 save
cargo test --release -p tor-consdiff lab088            # LAB088_DIFF_DIR=base.txt + diff.identity
cargo test --release -p p4-tor --features host,durable --test decoders088   # LAB088_G2_DIR
```

## Accept-Encoding and decoders (B)

The board no longer sets the #084 deflate-only switch, so direct directory requests
carry Arti's own header (`deflate, identity, x-tor-lzma, x-zstd` with both compression
features). Anonymized requests (onion-service descriptors) keep Arti's
`deflate, identity`. Both builds log the Accept-Encoding line as sent, in hex, from
`tor-dirclient` `util::encode_request` (one `tracing` line, target `lab088`): the
stock build is the tag `arti-v2.9.0` with only that line added
(`D:/t88/stock-arti`, default features plus `static-sqlite` for linking on Windows).

xz and zstd responses are read whole (within the request's object size limit) and
decoded in one shot into the response buffer: zstd with one `ZSTD_DCtx`
(`decompress_to_buffer`, room = the frame's content size or `ZSTD_decompressBound`,
at most the limit); LZMA-alone (what Tor sends as `x-tor-lzma`) with
`lzma_rs::lab::lzma_decompress_into`, whose dictionary is the output vector itself;
an `.xz` container still decodes through lzma-rs's xz decoder. An object that would
exceed the limit is `ResponseTooLong`, a broken stream an I/O error, a failed
reservation OutOfMemory: each fails the download and Arti asks the next cache.
liblzma is no longer linked.

## Ethernet (C)

| | |
| --- | --- |
| PHY | IP101 on the board, IEEE 802.3 generic driver of ESP-IDF 6.1.1, address 1, reset GPIO51, MDC 31, MDIO 52, 50 MHz reference clock from the PHY on GPIO50 (Waveshare and ESPHome pin maps) |
| Wi-Fi | not linked (`esp_wifi`, `esp_hosted` absent; the runner checks the ELF's symbols), the ESP32-C6 held in reset (enable GPIO54 low, read back) |
| DHCP | no hostname (empty name), no client id, no vendor class; every DHCP message is reported by fixed-field and option names only |
| Counting | link-time wraps of `tcp_connect`, `udp_send(to)(_if)(_src)` and `dns_gethostbyname(_addrtype)`; distinct TCP targets are checked against the relays of the current consensus and Arti's fallbacks |
| Clock | UTC in a CRC-checked 17-byte UART record (`SG88`), no SNTP |

## Build and COM8

```powershell
git -C D:/t82 apply experiments/arti-p4-eth/lab/lab088.patch   # on "lab086 state (start of #088)"
# lzma-rs: copy lzma-rs 0.3.0 to D:/t82/p4-deps/lzma-rs-0.3.0 and apply lab/lzma-rs-lab.patch
powershell -File experiments/arti-p4-eth/lab/build-eth.ps1            # D:/t88/eth/build
python run088.py PRIVATE backup|stage e1 D:/t88/eth/build|install e1
python run088.py PRIVATE run e1 RUN 0|7|8 [--cold] [--pull-after-min M]
python summarize088.py PRIVATE evidence/runs-088.json
python header088.py evidence/header-stock-arti-2.9.0.json evidence/header-stock-arti-2.9.0-warm.json --board PRIVATE evidence/header-proof-088.json
python privacy088.py PRIVATE_088 PRIVATE_086 D:/t88/twin
```

`install` writes the partition table (0x8000) and the app (0x10000) only. The table is
the #086 one; `nvs_keep`, `phy_init` and the SimpleGo core's NVS are compared with
private copies at every step.
