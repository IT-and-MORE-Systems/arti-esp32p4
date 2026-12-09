# Live Tor bootstrap on the ESP32-P4 (#080, LAB ONLY)

The pinned Arti 0.49.0 client bootstraps from the public Tor network on the
Waveshare P4 (COM8), builds circuits and opens one exit stream and one v3 onion
stream. The image is a laboratory image: guard state stays in RAM and is lost
at reset. [Results #081](../../docs/engineering/081-tor-bootstrap-results.md)

## What changed against the earlier labs

| Area | Change |
| --- | --- |
| Runtime | `CompoundRuntime` of the Tokio/rustls runtime, a sleep provider whose wall clock is the #049 platform UTC (fails closed to the epoch while the clock is untrusted), the p4-network stream provider in relay mode, and providers that refuse Unix and UDP sockets. TLS certificate time comes from the same platform clock. |
| Stream provider | `Provider::relays(slots)` admits public unicast IPv4 only (no private, loopback, link-local, multicast, broadcast, documentation, CGNAT or reserved ranges, no IPv6, no port 0). The endpoint mode of #052 is unchanged. The idle poll sleeps 10 ms: a shorter `usleep` than one FreeRTOS tick busy-waits on ESP-IDF. |
| Directory cache | `tor-dirmgr` feature `lab-compact-cache`: a RAM `Store` that keeps the newest usable consensus per flavor (the diff base), authority certificates and protocol recommendations. Microdescriptors are not cached twice: the running `NetDir` already holds them and `fill_from_previous_netdir` reuses them. No SQLite for directory data. |
| State | `arti-client` feature `lab-live`: the RAM `DeviceStateMgr` of #049 (16 KiB per object, 64 KiB total) for guards and circuit timeouts, and no keystore. |
| Clock | `DirMgr::netdir()` used `SystemTime::get()` (upstream TODO #2384); it now reads the runtime wall clock, which is the platform clock. |
| Image | `p4-tor-image` is the #078 image with the Hosted fix overlay. `tor.c` replaces the #052 diagnostic: provisioning over UART, station start, a station-loss reconnect worker (15 s, then 20 s backoff), resource and stack reports, then `tor_live`. `posix_ids.c` answers Arti's unix identity calls with one fixed non-root identity and an empty user database. |
| Threads | The Tokio session runs as a spawned task (the session future overflowed the 16 KiB main task). Threads created during `tor_live` take their stacks from PSRAM (`esp_pthread_cfg_t.stack_alloc_caps`); internal RAM stays for DMA, lwIP, Hosted and the FreeRTOS tasks. |
| Arti errors | `tor-error` captures no backtrace on `espidf`: the unwinder there is an `abort()` stub, and Arti builds a placeholder `Bug` on every first bootstrap. |
| Memory quota | Arti's memory-quota tracker gets an explicit 8 MiB bound; without an OS memory figure it would assume 1 GiB. |
| Size | The factory partition (4 MiB) is unchanged. The board build uses `opt-level = "s"`, `optimize_for_size` std, compiles out `debug!`/`trace!` (`release_max_level_info`) and drops zstd/xz (deflate remains). Keccak alone is built at opt-level 3. |

Unchanged on purpose: consensus signature and lifetime checks, relay identity
checks, path selection and the full relay list. Application streams only go
through Tor (`connect` by hostname to the exit, `.onion` with explicit onion
preference); the P4 resolver refuses local DNS.

## Build

Inputs: a verified #049 checkout and a #078 lab made by
`arti-p4-network/hosted78/generate.py` (its `p4-image` carries the Hosted fix
overlay; its `sdkconfig-fix` is the base configuration).

```powershell
python -B prepare.py D:/p48 D:/n78 D:/t80
powershell -File D:/t80/build-tor.ps1 -Lab D:/t80                 # sdkconfig-tor
powershell -File D:/t80/build-tor.ps1 -Lab D:/t80 -Profile torwnd  # larger TCP window
```

`build-tor.ps1` uses the project RUSTUP_HOME with nightly-2026-10-19, IDF 6.1.1
at `051e4c4e…`, `cargo build --locked` and the pinned lockfile (only the
`p4-tor` package is added).

Host measurement with the same client code (counting allocator, real network):

```powershell
cargo run --release -p p4-tor --features host,lab-live --bin host-measure -- WORKDIR 1 live
```

## COM8

`run080.py PRIVATE stage LABEL BUILD`, `run LABEL single|soak RUN` and `finish`
use the reviewed board procedure (`arti-p4-network/board.py`): backup and
verification of all 262,144 Guard bytes, factory-slot install only, recovery to
#049. The private folder holds the attempt ledger (at most 20 board bootstraps,
at least 60 s apart), raw UART captures and credentials; none of it is
published. The device prints `SG80 {json}` progress lines with bootstrap
percent and phase, bytes, internal and PSRAM heap (free, minimum, largest),
the counting allocator, socket counters and task stack reserves.

`summarize080.py PRIVATE evidence/runs-080.json` writes the public run summary
(allowlisted numbers only) and `flash_split.py MAP` the flash attribution.
`privacy080.py PRIVATE [MORE_PRIVATE...]` runs before every push. In mode
`soak` the device opens one stream per minute for 30 minutes (odd minutes exit,
even minutes onion) and requests one local station loss right after the
minute-10 stream.
