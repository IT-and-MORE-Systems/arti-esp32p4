# #181: a watch over the code we build on, and fuzzing

## 1. The watch

`.github/workflows/watch.yml` runs `ci/watch.py` every day at 05:17 UTC, on demand (Actions, watch, Run workflow), and when the watch itself is changed. GitHub starts the daily run only from the default branch, so it begins with the merge. Read-only token, no secrets, actions pinned by commit.

| What is watched | Against | How |
| --- | --- | --- |
| all 843 crates of our tree's `Cargo.lock` | RustSec's advisory database, cloned at each run | by name and version |
| the ten crates we vendor or patch | the same | by their published name and version |
| Arti | release tags above `arti-v2.9.0` | with what the change log says about security |
| zstd and SQLite, the C code in the archive | release tags above ours, and what OSV lists for ours | |
| ESP-IDF 6.1.1 | release tags above it, and Espressif's published advisories for 6.1 | |

**The trap.** A crate patched by path has no registry source in `Cargo.lock` (101 of ours), and cargo-audit passes over such crates. `watch.py` does not look at the source. Each run proves it first (`--selftest`): a made-up lock file with an old `ring` without a source and an old `tokio` with one; both must be found.

ring's own C and assembler code is covered by its RustSec advisories.

**Not covered:** the components of the device's firmware outside the archive (esp_hosted and others), and faults nobody has published.

### 1.1 A red run

GitHub writes to the account that last changed the schedule line of `watch.yml`. The run's summary has a table with every find.

1. Is the code concerned in the archive (last column), and can it be reached? The advisory's text says which function or feature.
2. If it concerns us: plan the new version. The run stays red until then.
3. If an advisory does not concern us: an entry in `ci/watch_allow.json` with `id`, `reason`, `added` and `expires`, at most 90 days later. After that day the run is red again, with the entry named.

ESP-IDF advisories that name no 6.1 version are listed below the table and do not make the run red, nor do unmaintained crates.

### 1.2 The first run

[2026-12-30, commit of the watch](https://github.com/IT-and-MORE-Systems/arti-esp32p4/actions/runs/52781197354): red, seven finds.

| Find | In the archive | Can it be reached | What was done |
| --- | --- | --- | --- |
| RUSTSEC-2023-0071, rsa 0.9.10: timing of private key operations (Marvin) | yes | no: the archive only checks signatures, with public keys | set aside to 2027-03-30; there is no repaired release |
| RUSTSEC-2026-0649, serde_json 1.0.154: RawValue from a Map | yes | no: needs the feature `raw_value`, which our build does not have | set aside; 1.0.157 proposed |
| RUSTSEC-2026-0650, serde_json 1.0.154: stack overflow while parsing a Value | yes | no: the same feature | set aside; 1.0.157 proposed |
| RUSTSEC-2026-0659, serde_json 1.0.154: maps with bool keys | yes | no: nothing reads such a map | set aside; 1.0.157 proposed |
| RUSTSEC-2026-0387, crypto-bigint 0.5.5: not constant in time | no | no | set aside; comes with Arti's own update |
| zstd 1.6.0 is out, we have 1.5.7 | yes | its notes name memory faults in functions we do not call (dictionaries, multithreaded and sequence compression) and one in streaming decompression of malformed data, which stock Arti uses and we do not; not checked line by line | **open, the run stays red:** the update is proposed. It needs our patch of `zstd_decompress_block.c` made again |
| SQLite 3.55.0 is out, we have 3.54.1 | yes, linked | the directory store of the device is our own, not SQLite; OSV lists nothing for 3.54.1 | **open, the run stays red:** update with the next change of the tree |

**RUSTSEC-2026-0620** (2026-11-29, curve25519-dalek, wrong results of the AVX-512 code): not a find. Our tree has 5.1.0, the repaired version, which Arti 2.9.0 brought; and only x86-64 was ever affected.

Arti 2.9.0 and ESP-IDF 6.1.1 are the newest releases. Unmaintained crates in the archive: `humantime` and `paste`.

No dependency was changed.

## 2. Fuzzing

`fuzz/` holds the targets, `ci/fuzz.py` builds and runs them in the rebuilt Arti tree: libFuzzer, coverage from Rust and from libzstd's C code, the address sanitizer over both, overflow checks on.

| Target | Code | It fails when |
| --- | --- | --- |
| zstd | the x-zstd decoder that keeps its history on the memory card or in pieces, and our hook in libzstd | the text or the verdict is not that of the stream decoder stock Arti uses; input in pieces and at once give different results; a request or the sum of them passes a fixed limit; any memory error, panic or endless loop |
| clock | the time estimate from what relays say (NETINFO) | an estimate is accepted against the rule (three relays, the median, a strict majority within 30 s); the clock goes below its floor or jumps; any overflow or panic |

Input is not taken as bytes only: from its first numbers a target builds valid frames, texts with near and far repeats, or orders of events, and then damages them. So a run gets past the outer format from the first input on. Everything is made up.

**Known and harmless:** a zstd frame that declares a size and ends with an empty block instead is refused by the stream decoder only when it holds the frame in one piece, and taken as an empty text by ours. The target leaves this one case out.

### 2.1 Runs of 2026-12-30

In a container with 8 of the PC's 16 threads, 50 minutes each, with other work beside them:

| Target | Executions | Code points | Lines of the code it is for | Failures |
| --- | --- | --- | --- | --- |
| zstd | 59,302 | 4,862 | `lab_zstd.rs`: 307 of 347 (88 %) | none |
| clock | 364,958 | 1,082 | `clock.rs`: 151 of 169 (89 %) | none |

The code points of zstd include libzstd's own C code. An input of zstd makes texts of up to 1 MiB, which is why it is slow.

**Each target finds a planted fault:** history read back one byte late (zstd, after 6 s), an estimate without a majority (clock, after 1 s).

The clock target's first version failed in CI after a minute: it made up clock differences of 292 million years, which no relay can state (its time has 32 bits). The target now stays below 8,900 years; the clock's code is unchanged.

### 2.2 In CI

The job `fuzz` of `ci.yml` runs on every push: the saved corpus (`fuzz/corpus.zip`), then a minute for each target. A failure prints the target's name and nothing else. The input is not kept.

### 2.3 On a PC

In a Linux container with clang and the pinned nightly:

```
export CARGO_TARGET_DIR=/work/target
python3 ci/arti_tree.py build /work/arti
python3 ci/fuzz.py build /work/arti
python3 ci/fuzz.py run /work/arti --seconds 1800 --work /work/corpus --keep /work/found --jobs 8
```

What `--keep` writes stays on the PC. A fault is reported to Sascha first and is not described in a commit, a pull request or a log.

### 2.4 Where bytes from outside are read

In the order of the work. "Target" means published here.

| Place | Who can influence it | Target |
| --- | --- | --- |
| compressed answers: x-zstd | directory cache | zstd |
| compressed answers: x-tor-lzma, deflate, identity; the answer's headers | directory cache | to follow |
| a consensus diff applied through the card | directory cache | to follow |
| the streamed consensus parser and its rows | directory cache | to follow |
| microdescriptors and their rows | directory cache | to follow |
| the directory slots and the compact file | the memory card | to follow |
| the time in NETINFO | relay | clock |
| cells, onion service descriptors | relay, onion service | none planned: Arti's own code, unchanged |
| certificates | directory cache | none planned: Arti's own parser and checks |

