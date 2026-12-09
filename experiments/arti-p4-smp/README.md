# SimpleX over Tor on the ESP32-P4 (#086, LAB ONLY)

The SimpleGo core (read only, pinned at `5232f3f`) runs on the Waveshare board in
`TOR_STRICT` and talks to a SimpleX CLI on the PC. Every byte of the board's
traffic goes through the Arti client of the #082/#084 lab.
[Assignment #086](../../docs/engineering/086-smp-over-tor.md),
[results #087](../../docs/engineering/087-smp-over-tor-results.md).

## Parts

| Path | What it is |
| --- | --- |
| [`components/simplego_tor`](../../components/simplego_tor) | The Tor transport behind the core's frozen transport API v1: stream connect by name or onion, per-contact isolation tokens, status and lifecycle, status rows. `rust/` is the Rust side (built into the lab's `p4-tor` crate as `src/sgtor/`), `sg_transport_tor.c` the C glue. |
| `device/` | The headless device app (ESP-IDF 6.1.1): Wi-Fi from a UART record, the core's test console, the flash owner, the resolver guard, memory rows. |
| `lab/smp086.patch` | Diff of the Arti lab (`D:/t82`) against its #084 state `6ed6556`: `TorClient::lab_netdir()` (observation only, for the D4 check), the save heap window, wiring for `sgtor`. |
| `lab/build-archive.ps1`, `lab/build-device.ps1`, `lab/zstd_rename.py` | Build the Tor archive (Rust, with `malloc`, entropy and zstd symbols renamed so they cannot clash with the core) and the device image. |
| `run086.py`, `board086.py` | COM8 runner: install, erase, the D1 to D6 scenarios with SimpleX CLI 7.1.5 over its WebSocket API. |
| `g2/` | Decoder memory measurement for zstd and xz directory objects (G2). |
| `evidence/` | Public results: numbers, fixed names, hashes. |

## Transport rules

* Exit streams to a name resolve at the exit (`RESOLVE` in Tor), never on the board.
  `getaddrinfo`, `gethostbyname(_r)` and `getnameinfo` are wrapped and refuse.
* One isolation token per contact and relay; equal tuples share a circuit, different
  tuples never do.
* An exit stream that fails with a remote timeout, network failure or resolve failure
  is tried again on a new circuit, at most three attempts, as C tor does for
  `END` reasons on a not yet open stream. The retry only makes isolation stricter.
* There is no direct path. When Tor is not ready the transport reports it and the
  core waits.

## Build

```powershell
git -C D:/t82 apply experiments/arti-p4-smp/lab/smp086.patch
# copy components/simplego_tor/rust/{arti,board_smp,mod,tokens,transport}.rs to D:/t82/p4-tor/src/sgtor/
powershell -File lab/build-archive.ps1 -BuildDir D:/t86/dev/build-dns
powershell -File lab/build-device.ps1 -Variant dns     # or -Variant onion
```

`build-device.ps1` checks the IDF revision and that the SimpleGo clone is clean at
`5232f3f`. The relay addresses come from a private sdkconfig fragment, by path only.

PC twin (same transport, files instead of flash):

```powershell
cargo build --release -p p4-tor --features host,durable --bin host-smp
host-smp WORKDIR PRIVATE/relays.json checks probe=10
```

## COM8

`run086.py PRIVATE stage|install|erase|run …`. The private folder holds the Wi-Fi
record, the relay list, the attempt ledger, raw UART captures and the CLI profiles.
Receipts hold numbers and hashes only: message text is never printed by the board,
only its length and an FNV-1a 64 hash; invitation links stay in the private capture.

D2's CLI reaches the onion relay through the official Tor (the board's invitation
names only the onion address). Lab setup on D: (not part of the repository):
Tor Expert Bundle for Windows from torproject.org, signature checked with
`gpg --verify` against the Tor Browser Developers key
(EF6E 286D DA85 EA2A 4BA7 DE68 4E2C 6E87 9329 8290), a torrc with
`SocksPort 127.0.0.1:9056`, `ClientOnly 1`, `ORPort 0`, `ExitRelay 0`. `run086.py`
starts and stops it for D2 (`TOR_EXE`, `TORRC`).

## G2

```powershell
python -I g2/fetch.py OUTDIR AUTHORITY:PORT
cargo run --release --manifest-path g2/Cargo.toml -- OUTDIR/full.zstd zstd
```

Results in [`evidence/g2-decoders.json`](evidence/g2-decoders.json).
