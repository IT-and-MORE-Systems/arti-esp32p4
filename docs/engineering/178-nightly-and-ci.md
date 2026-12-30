# #178: a nightly soak on COM8, and CI on every push

## 1. The nightly soak

**What runs.** Every day at 23:00 the Windows task "SimpleGo Native Tor nightly" starts `nightly.py` on the desk board (COM8), with image r175f as it is. It runs to 07:00 and leaves Tor stopped and wiped with the load off. What "clean" means: [174-definition.md](174-definition.md) with the departures of [178-definition.md](178-definition.md), fixed before the first night.

A night, in order:

1. The board's identity is checked. If it runs another image, r175f is installed (normal app flash only).
2. The first boot and its stop.
3. Blocks of 4 cold starts, 1 refresh and 5 stop/wipe/start cycles; load on in every second block, a full refresh in every fourth, three more onion streams in blocks 3, 4, 7, 8. The block number carries over to the next night. While nothing of a block can be done, extra cold starts and cycles fill the time (178-definition.md, section of 2026-12-29).

Case (c) of #176 is not part of the nights since #179; why, and what a next lab image needs for it, is in the same section.

**What it leaves**, in `C:\Projects\SimpleGo-private\nightly\` (private, never in the repository):

- `summary.md`: one row per night and the running totals per image for cold starts, refreshes and cycles. Images are never mixed; trials are listed and not counted.
- `nights\NAME\night.md`: every case with its verdict, times, stop times, free blocks and bytes left after each wipe, internal RAM and first onion open.
- `nights\NAME\`: the raw logs, gzip. 14 nights are kept; a night with a fault (the file `FAULT`) is never removed.
- `launcher.log`: why a start did not happen.

**It does not start** when COM8 is missing or busy, the board is not the one of the identity check, the image in `matched\` is not r175f, or one of the files `PAUSE` or `HELD` exists. A start that was missed is not caught up.

**HELD.** On the second panic or unexpected reset, on a damaged heap or wipe, or when the board stops answering, it is held in its ROM loader and the file `HELD` is written. Look at that night's logs, then delete the file.

**Needs.** The PC on, the user logged on (the task asks for no password and no admin rights), the sessions of nothing else on COM8. The run keeps the PC awake; it does not wake a sleeping PC.

| To | Command (PowerShell) |
| --- | --- |
| pause | `New-Item C:\Projects\SimpleGo-private\nightly\PAUSE` |
| resume | `Remove-Item C:\Projects\SimpleGo-private\nightly\PAUSE` |
| stop a night that runs | `Stop-ScheduledTask -TaskName 'SimpleGo Native Tor nightly'` (the board keeps running as it was; the next start stops and wipes it) |
| remove the task | `Unregister-ScheduledTask -TaskName 'SimpleGo Native Tor nightly' -Confirm:$false` |

The runner and its inputs are copies under `nightly\tool\`, so changing a branch does not disturb a night. After a change to the runner: `python -B experiments\arti-p4-desk\nightly.py setup C:\Projects\SimpleGo-private\nightly C:\Projects\SimpleGo-private\176` (with the IDF 6.1 Python).

**Self test** (no board): `nightly.py --selftest C:\Projects\SimpleGo-private\174 C:\Projects\SimpleGo-private\176`. It simulates the order of a night, checks the guards of a start, and judges both earlier runs again. Before the first night: #176 gives the same verdict in all 75 cases; #174 differs in 2 of 203 (cases 3 and 13, whose live verdicts were already known to be wrong).

**For the next archive** (#179, no code change now): after a stop has been asked for, Tor can still report the phase "ready" for about a second. An application that waits for "ready" after a restart must not take that report for the new start's.

## 2. CI

`.github/workflows/ci.yml`, on every push and pull request, five jobs:

| Job | What it does |
| --- | --- |
| tree | rebuilds our Arti tree and compares the git tree hash with the lab's HEAD |
| rust | the host suites of [175](175-first-connection.md) section 7 on that tree, with nightly-2026-10-19, without a network |
| c | the component's host tests: `test/host_region/run.sh` on ESP-IDF 6.1.1's heap code, `test/host_nvs/run.sh` (#179: a power cut while its NVS replaces the Guard state), and the status header test |
| fuzz | the saved corpus and a minute for each target of `fuzz/` (#181, [181-watch-and-fuzz.md](181-watch-and-fuzz.md)) |
| guards | `archive.cmake` is well formed, the upstream patch has its blob, no archive, capture or key file, privacy of the changes (file and line only) |

**The tree.** `ci/arti_tree.py` takes the tag `arti-v2.9.0` (commit `1feb307b...`), the published sources of ten crates and of esp_hosted 3.1.0 (pinned in `ci/arti-tree.json`), and `ci/cumulative.patch` (3.7 MB, our changes only). The result is tree `dfcc8e4bf526014a2a920368853b589581aae4a8`, the HEAD of the lab tree (`D:/t82`, commit `d533ec6a`), proven on the lab PC from the public tag.

- The old lab patches under `experiments/` cannot give this tree: they hold none of the vendored sources, and they begin at #092. They are unchanged.
- The patch is against the tag **and** the published sources, not against the tag alone: a plain diff is 52 MB, mostly third-party files (ring, esp_hosted). `arti_tree.py export` writes the patch again after a change to the lab tree; the pinned tree hash in `arti-tree.json` must follow.
- The component's Rust files (`components/simplego_tor/rust/`) are copied over the tree before the suites run, so a change to them is tested.

**Security.** `permissions: contents: read`, both actions pinned by commit, no secrets, no `pull_request_target`, older runs of a branch cancelled. The Rust tests run in a network namespace with loopback only, so nothing can reach the Tor network. The guards' list of known harmless hits (`ci/guards_allow.json`) holds hashes, not values; it covers test addresses of upstream code and the serial captures committed before this.

**Guards privacy, and its limit.** It looks for shapes (addresses, onion names, keys, server addresses, e-mail, Wi-Fi settings). It does not know the private values (relay names, SSID); that stays the local check before a push (`privacy092.py`).

### 2.1 What CI does not cover

- **`board_smp.rs` and `hw.rs` are not compiled**: they are behind the `board` feature. Tests only read `board_smp.rs`'s source.
- **No ESP32 build.** It would need: ESP-IDF 6.1.1 at its commit with the esp32p4 toolchain (about 2 GB, or Espressif's container pinned by digest), the riscv32imafc-esp-espidf std build with `-Zbuild-std`, the component manager's downloads, and a build of about an hour. A build could then compare sizes, not behaviour.
- **No board**: nothing about READY, stop times, memory on the device or the radio. That is the nightly soak.
- **No real directory data** and **no Windows**: the tests named under "skipped" below.
- The lab-only Python runners are not tested.

### 2.2 Times and results

Measured on `ubuntu-24.04` on 2026-12-28, run of commit `70437eb`, all four green:

| Job | Time | Result |
| --- | --- | --- |
| tree | 10 s | tree identical |
| rust | 19 min (build 9.5 min with a partial cache, about 13 min without one; suites 8.6 min) | 773 passed, 0 failed, no retry |
| c | 81 s | all host tests and the 12 header tests |
| guards | 9 s | no fault |

Counts against [175](175-first-connection.md) section 7: dirmgr 77, hsclient 12, netdir 53 and 52, dirclient 33, circmgr 75, guardmgr 43, 65, 53, 65 and p4-network 7 are the same; persist has one more in each of its three feature sets (19, 29, 43); p4-tor 135 passed and 24 skipped, 159 as there; beside the stock crate 4 passed and 3 skipped.

**Skipped by name** (in `ci/rust_suites.py`, listed in each job's summary), all because they need the private copy of a real directory:

- beside the stock crate: `private_directory`, `large_requests_and_old_save_133`, `refresh_after_refresh_as_stock_175`
- p4-tor: `old_slot_read_new_slot_32k_142`, `consensus_and_diff_to_card_census_139`, `consensus_zstd_census_139`, `md_lzma_pieces_no_request_of_128k_139`, `md_zstd_census_139`, `census_load_without_compact_156` (without the copy it returns early and would count as passed)
- p4-tor, each in two test binaries: `changed_byte_gets_the_ram_verdict`, `cold_download_against_stock`, `cut_body_leaves_no_file`, `real_body_to_file_equals_ram`, `changed_between_write_and_read_refused`, `cut_download_leaves_no_usable_entry`, `real_mds_card_against_ram`, `refresh_through_the_card_against_stock`, `streamed_consensus_signatures_and_mutations`

No test had to be skipped for Windows. The eight stop tests are `#[ignore]` in the source and are run one by one with `--ignored`.

**Each job was seen failing** and repaired by the next commit:

| Job | Planted fault | What it said |
| --- | --- | --- |
| rust | an await in `board_smp.rs` that does not see a stop | `every_await_of_the_session_sees_a_stop` failed; the other 772 passed |
| c | a wrong expectation in `test_need_154.c` | `FAIL 46: cold start in an empty region` |
| guards | an empty `.a` file and a made-up hardware address | both named by file and line, without the value |
| tree | another pinned tree hash | `FAIL tree dfcc8e4b..., expected dfcc8e4c...` (rust fails with it, at the same step) |

**Found by the first run:** `test_status_header.py` had been failing unnoticed. The start header had gained `simplego_tor_set_exits` (#172) and five statistics structs (#113 to #156) that the test did not know. The test now lists the function and every struct's fields exactly; no header and no component code changed. **These lists are the review gate, so read them** before this is merged.

## 3. Before the first night

The first night is the scheduled start of 2026-12-28 at 23:00. It was written by day, so the board path was tried twice with `--trial` (listed in the summary, never counted):

| Trial | Cases | Outcome |
| --- | --- | --- |
| 10:02 to 10:40 | 10: 9 clean, 1 invalid | the install of r175f after the identity check, the boot, case (c) `prep`, the card's mend, 5 cycles, the end. **The runner then crashed** compressing its own open log; repaired (commit `95ebcbc`) |
| 10:44 to 10:59 | 3: 2 clean, 1 invalid | ended by itself, logs compressed, rows written |

Both `prep` cases are INVALID because nothing was missing at the forced save (READY came 351 s after the start in the first), so case (c) stays untried and the first night tries it again. No trial ran `gap`, a refresh, a block under load or three more streams; those paths are #174's and #176's code, and the simulation's.
