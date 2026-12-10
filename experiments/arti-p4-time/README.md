# Trusted time without the PC (#090, LAB ONLY)

The #088 Tor-over-Ethernet client on the Waveshare ESP32-P4, with a wall clock that
comes neither from the PC nor from any clearnet time service.
[Assignment #090](../../docs/engineering/090-trusted-time.md),
[results #091](../../docs/engineering/091-trusted-time-results.md).

## Parts

| Path | What it is |
| --- | --- |
| `lab/lab090.patch` | The Arti lab (`D:/t82`) against its #088 state (commit "lab088 state (start of #090)", the working tree of `lab088.patch` with the vendored lzma-rs). Apply with `git apply --ignore-whitespace` (Cargo.lock line ends). |
| `lab/build-time.ps1`, `lab/export-patch.sh` | Build the Tor archive and the device image; write the patch. |
| `device/` | The #088 device app with the run record `SG90` (no time), the RTC handoff and the soft reset. |
| `run090.py`, `board090.py` | COM8 runner and flash checks. |
| `summarize090.py`, `twin090.py`, `privacy090.py` | Public summaries of the board and twin runs; privacy check before every push. |
| `evidence/` | Public results: numbers, fixed names, hashes. |

## The clock

| Source | Use |
| --- | --- |
| Floor in flash | The newest valid-after of a verified consensus: the stored floor in `tor_state` and the newest valid-after of the directory snapshot in `tor_dir`; with neither, the image's build floor (2026-12-10 00:00 UTC, in the app). The clock never goes below it. |
| Authenticated relays | Fallback directories picked at random from Arti's built-in list (built-in Ed25519 and RSA identities). Arti's own channel manager builds each channel on a runtime whose wall clock is the floor, checks the certificates against it and the identities against the built-in ones, and reports `ClockSkew` from the relay's NETINFO cell. A failed handshake (expired certificates included) gives nothing. |
| Verified consensus | After Arti is bootstrapped, the estimate must lie inside the valid-after to valid-until window of the consensus Arti holds (its signatures were checked when Arti accepted it). The floor then rises to its valid-after. A consensus older than the floor is refused as replayed or stale. |
| RTC | After a soft reset with power on (reset reason SW, panic or watchdog), the RTC reading seeds the provisional clock. It is checked again by the relays like any other start. |

Rule (`p4-tor/src/clock.rs`): at least three distinct relays; the median of all of them;
at least three, and a strict majority, within 30 s of the median; the result not below
the floor; once a consensus is held, the result inside its window. A handshake slower
than 10 s is not used. Until the rule holds the status is not ready with its reason
(`too_few_sources`, `inconsistent`, `below_floor`, `consensus_older_than_floor`,
`outside_consensus`, `no_consensus`), and no stream starts. The clock is an offset on the
monotonic clock (`Instant`); the monotonic clock is never changed.

Order at start (`p4-tor/src/timesync.rs`): provisional clock from the floor (or the RTC or a
laboratory start time, lifted to the floor); probe rounds of five fallbacks (up to four
rounds, 20 s apart); on an accepted median the platform clock is set
(`Source::TorVerified`, the only source the platform clock trusts besides development
mode) and the libc clock with it; only then is Arti built and bootstrapped; then the
consensus window check. Every stream checks the window again.

Arti is unchanged in what it checks: certificate lifetimes, consensus lifetimes and
signatures, path rules, Guards, vanguards-lite and padding are Arti's. The probe uses
Arti's `ChanMgr` and `ClockSkew` as they are.

## Small items (E)

| Change | Where |
| --- | --- |
| zstd room: 8 times the compressed size first, zstd's bound only when that is too small. When the bound is already the smaller (a full consensus: bound 1.07 times the text, 8 times the input 1.76 times), the bound first and only. Image `t1` (the board runs up to D5) reserved 8 times first without that comparison; `t2` has it. | `tor-dirclient` `lab::decode` |
| The consensus diff is applied on a blocking task (`Blocking::spawn_blocking`, result over a oneshot channel). `DIFF_ACTIVE` and `DIFF_EPOCH` mark it for the board's timing check. | `tor-dirmgr` `bootstrap.rs` |
| The update watcher records how late its 1 s tick runs, overall and during a diff; mode 9 starts an extra exit stream when a diff starts and a 100 ms heartbeat while it runs. | `p4-tor` `board.rs` |

## Twin and board

```powershell
cargo test --release -p p4-tor --features host,durable --test clock090 --test decoders090   # LAB088_G2_DIR=D:/t86/g2data
D:/t82/target-host/release/host-time.exe D:/t90/twin/RUN cold|warm [streams] [liars=S,..] [per_round=N] [rounds=N] [start=+S|-S]
powershell -File experiments/arti-p4-time/lab/build-time.ps1                       # D:/t90/eth/build
python run090.py PRIVATE backup|stage t1 D:/t90/eth/build|install t1
python run090.py PRIVATE run t1 RUN 0|9|10 [--cold] [--lab-start-offset-s S]
python summarize090.py PRIVATE evidence/runs-090.json
python twin090.py D:/t90/twin evidence/twin-090.json RUN=ARGS ...
python privacy090.py PRIVATE_090 PRIVATE_088 PRIVATE_086 D:/t90/twin D:/t88/twin
```

The twin reads the PC's clock only as the reference (`ref_ms`, `err_ms` in its output)
and, with `start=`, for the wrong start time a test injects. The board runner sends no
time in normal runs; `--lab-start-offset-s` (D3) sends the PC's time plus the offset as
a deliberately wrong start. `install` writes the partition table (0x8000) and the app
(0x10000) only; `nvs_keep`, `phy_init` and the core's NVS are compared with private
copies at every step.
