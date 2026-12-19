# #150 results: the small region leak per stop/start cycle

Code and host tests only, 2026-12-19, branch `feat/leak-tail` from main `e806435` (archive 0.145.0). No board, no COM8,
no COM14, no archive. Lab (Arti tree `D:/t82`): `04a6ad3` on top of `5e0a492` (r145a state). 1 KB = 1000 B.

| Step | Result |
| --- | --- |
| 1. TLS audit | **The TLS wrap is not the leak.** Nothing of it lives in the region, and over #147's ten cycles the tables made and freed rise together (live 10 to 12, flat). The `tls[2]`/`[3]` growth (+11 a cycle) is the count of threads that end per cycle, each table freed. Details below |
| 2. Generation tags | **Done (lab, `CONFIG_SIMPLEGO_TOR_GENS_150`, needs labels).** Every region block carries the start that made it. The label table stays across starts (only the per-activity figures restart). After each stop: rows `SG150 gen` (start, activity, blocks, bytes) and `gen_misc`. Reader: [`gens150.py`](../../experiments/arti-p4-desk/gens150.py) |
| 3. Cause and fix | **A cause found by reading, not yet proven on the board:** the lab's channel log `tor-chanmgr/src/lab.rs` (`LOG`, up to 64 records) kept its records across a stop. Each record holds a `Vec` (relay identities, 52 B) and a `Weak<Channel>`, and that `Weak` keeps the channel's whole `Arc` allocation alive. Fix: `lab::end_session()` drops them when the `tor` thread ends (`board_smp.rs`). `built()` still counts every channel. The row `tor_thread_end` reports how many records were dropped (`chan_log`) |
| 4. Host tests | All pass. TLS cycle test with keys made per start: 20 cycles, flat after cycle 1. Region tests #131 to #145 and the new `test_gens_150`: PASS. Side by side: 5 tests, 0 differences. Regression and crate suites: table below |
| 5. r150a | Built, **not flashed** (see the end) |

## 1. Thread-specific data: what exists per thread and per key, and when it goes

Sources: ESP-IDF 6.1.1 `components/pthread/pthread_local_storage.c` (`pthread_key_create`, `pthread_key_delete`,
`pthread_setspecific`, `pthread_cleanup_thread_specific_data_callback`, `pthread_internal_local_storage_destructor_callback`)
and `components/pthread/pthread.c` (`pthread_create`, `pthread_task_func`, `pthread_exit`, `pthread_join`, `pthread_detach`).
Rust std nightly-2026-10-19: `library/std/src/sys/thread_local/os.rs` (`Storage`, `destroy_value`), `guard/key.rs` (`CLEANUP`),
`thread/current.rs` (`CURRENT`, `drop_current`), `key/racy.rs` (`LazyKey`: one key per static, created once, deleted only when a
racing creation loses). Our wrap: [`sg_tor_tls.c`](../../components/simplego_tor/sg_tor_tls.c).

| What | Made | Freed | Survives a thread's end or a key's deletion? |
| --- | --- | --- | --- |
| ESP-IDF key entry (`key_entry_t`, 12 B, `malloc`) | `pthread_key_create` | `pthread_key_delete` | No. Rust std creates one key per `thread_local!` static and never deletes it, so the number of keys does not grow per start (`tls[0]` = 3 in every row of #147) |
| ESP-IDF value list (`values_list_t`) and entries (`value_entry_t`) | first `pthread_setspecific` of the thread; one entry per key set | the walk in `pthread_exit` (before the task is deleted) or, for a FreeRTOS task, the idle task's deletion callback | No. Every entry and the list go in the walk. A value the walk appends is walked in the same pass |
| Rust `os::Storage` value (a `Box`, Rust heap, so in the region) | first access on the thread | `destroy_value`, from the walk | No |
| Rust thread handle (`CURRENT`, key without destructor) | `set_current` at spawn | `drop_current` on `CLEANUP`'s second (RUN) call | Before #139 it survived (ESP-IDF dropped the value first). Since #139 it does not: the value sits in the wrap's table until the walk is over |
| Wrap: per-thread table (`sg_tls_t`, about 140 B, `calloc`, outside the region) | first set of a key without destructor | `table_end` after a full turn with no set, or at once on another task | No. On the board: made − freed = live = 10 to 12 in every row of #147, and `foreign` 0 |
| Wrap: key slots (`s_plain[32]`, static) | `pthread_key_create` without destructor | `pthread_key_delete` | No (static, no allocation) |
| Wrap: value of a deleted key | – | only from the deleting thread's table; other threads' tables keep it until they end | One finding, not a leak. A thread that did not delete the key still sees its old value under the next key that gets the same number (ESP-IDF numbers a new key head + 1, so numbers come back). ESP-IDF's own lists do the same (the comment in its `pthread_key_delete`). Rust std never deletes its keys, so this does not apply to Tor. The cycle test shows it (19 of 19 cycles) |

Not in the region: every allocation of `pthread_local_storage.c`, `pthread.c` and `sg_tor_tls.c` is a C `malloc`/`calloc`
(`MALLOC_CAP_DEFAULT`), and the region carries PID7 only (#130). Only Rust's heap, Tor's stacks (#131), Tor's mutexes and
condition variables (#137) and the SD DMA buffers go there. Internal RAM was flat in #147, so the C side keeps nothing.

From #147's capture (counts only): the region's mutexes and condition variables in use (`sync[0]`, `[1]`) are flat while
running (about 207 / 18) and after each stop (about 125 to 131 / 20). The condition variables made (`sync[3]`) rise by about 12
a cycle (one Parker per thread), all freed. The Rust heap's live blocks at READY rise by about 16 a cycle (3,261 to 3,404 over
nine cycles). So the leftover is **Rust heap blocks of earlier starts**: not stacks, not sync objects, not TLS.

## 2. Generation tags (lab)

`sg_tor_arena.c`, only with `CONFIG_SIMPLEGO_TOR_LABELS_145` and `CONFIG_SIMPLEGO_TOR_GENS_150` (both off in the archive):

- `label_gen`: the current start (counted in `sgtor_arena_begin`, 1 for the first start, 0 before it). Each slot of the label
  table also has a 16-bit generation (`gen[131072]`, 256 KiB of the device's PSRAM outside the region).
- At a start only the per-activity figures restart (`memset` up to `tab`). The table stays, so a block keeps its activity and
  its start until it is freed.
- When a block of an earlier start is freed, it counts in `old_free` (and in `unknown_free`, as in #145), not in this start's
  figures. So the meaning of `SG145 act` is unchanged: it shows this start's own blocks.
- `sgtor_label_gens(out, max, misc)`: the live blocks grouped by (start, activity), with blocks and bytes. `misc` = [start now,
  blocks counted, `old_free`, groups that did not fit]. `lab113.c` prints `SG150 gen` / `gen_misc` after every wipe, next to
  `SG145 act`. `build-desk.ps1 -Gens150` (needs `-Labels145`).

Host test [`test_gens_150.c`](../../components/simplego_tor/test/host_region/test_gens_150.c) on ESP-IDF's heap code, 20
cycles. Each start keeps one `start` block, leaves one `circuit` block and frees the block left two starts earlier. After each
stop every live block is listed under its start and activity with its exact bytes, nothing else is listed, the start's own
`circuit`/`start` figures count only its own blocks, and `old_free`/`unknown_free` are 1. With generation tags off: no groups,
#145's behaviour. **PASS** both ways.

## 3. The cause and the fix

The lab's channel log (`tor-chanmgr/src/lab.rs`, #092) records every verified client channel for the clock: identities
(`Vec<u8>`, 52 B), skew, times, and a `Weak<Channel>` (used by `open()`). It keeps up to 64 records **across stops**. A `Weak`
keeps the channel's `Arc` allocation (the `ArcInner<Channel>`) alive after the channel is dropped. So each channel of a start
left about two Rust blocks in the region, and later starts added more until the log reached 64 records. The clock's
re-estimate (`p4-tor/src/timesync.rs::reestimate`) skips records older than its session's origin (`o.at < origin`), so
records from earlier sessions were never read again. Dropping them at the stop changes no result.

Fix (lab tree, `tor-chanmgr/src/lab.rs`): `pub fn end_session() -> usize` drops the records and keeps the count (`seq`,
`built()`). [`board_smp.rs`](../../components/simplego_tor/rust/board_smp.rs) calls it when the `tor` thread ends, after
`t::forget_session()`, so the region wipe reaches the freed blocks. It reports the number dropped in `tor_thread_end`
(`chan_log`). Unit test `lab::test::end_session_drops_records_keeps_count`: PASS. No security check and no request is touched:
the module only observes.

**How sure:** the size fits (about 2 blocks per channel; #147 measured +19 blocks and +1.4 KB a cycle, about 75 B a block: the
52 B identity `Vec` plus the channel's `ArcInner`). But the log is capped at 64 records, so it should stop growing after about
4 to 7 starts. #147's L series still grew in cycles 8 to 10 (+35, +6, +7). So it may not be the only cause. A scan of the lab's
other globals found nothing else that grows per start. The lab_prof timelines are capped and full after the first start. The
dirclient traces are taken each start. The rest hold one value each. **The board must confirm this**: run r150a's L case, then
check `chan_log` at each stop, and check `SG150 gen` for groups with age > 0 that grow from cycle to cycle. If such groups remain,
their activity is the next lead.

Tor's threads are **not** kept across stop and start: per-thread data is not the cause (section 1).

## 4. Host tests

| Test | Profile | Result |
| --- | --- | --- |
| `host_region/run.sh` (WSL gcc -m32): #131 region, #137 sync and refusal, #133 region (two), #133/#135/#137/#139 ETA, #139 TLS idf/wrap, **#150 TLS keys**, #141 zones (2 × 6 runs), #142 replay (0 of 20), #145 labels replay (0 of 20), **#150 gens on/off** | -O1 | **PASS** all |
| `test_tls_139 keys` (#150): 20 cycles, 3 keys made per start (2 without destructor, 1 with), used by 8 of 9 threads, 2 persistent threads, keys deleted at each stop | | **PASS**: handles 0, blocks +6 after cycle 1 and +6 after cycle 20 (the two persistent threads' tables and lists), keys 3, tables live 2, spill 0 |
| tor-chanmgr `lab::` | debug | **PASS** 1 |
| tor-netdir-sbs `side_by_side` | release | **PASS** 5, 0 differences (`fails` 0 in every SBS row) |
| tor-netdir lib + `lab_live_145` | debug | **PASS** 49 + 1 |
| tor-dirmgr lib (`lab-private-cache, lab-compact-cache, static`) | release | **PASS** 66 |
| tor-consdiff | debug | **PASS** 17 + 2 |
| tor-dirclient | debug | **PASS** 26 |
| p4-tor, all 33 test files (#088 to #145: `arena_114` ... `xz_099`, among them `region_130`, `cold_122`, `refresh_121`, `stream_120`, `pack_109`, `gate_145`) | release | **PASS** 98, 0 failed; ignored 3 as before: `region_130` 2 flow-only, `leak_137` (#137's known host-only +16 B a cycle, left as it was) |

Own target dir `D:/t150/tgt-rel` (deleted after the run). Private directory copies by path only (`SG_DIR_117`, `SG_COLD_122`).

## 5. r150a

Settings as r145a (labels on, return-address tags off), plus generation tags:
`build-desk.ps1 -Out D:/t150/desk-r150a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip
-PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133 -Labels145 -Gens150` (pwsh 7, started from PowerShell).

- `D:/t150/desk-r150a/build/sg_desk_device.bin`, 6,058,400 B, SHA-256
  `dfef4147d4f96ac24178807b5c508076f65b4d3cbf4d0f99507825a0d744198a`.
- `sdkconfig`: `CONFIG_SIMPLEGO_TOR_LABELS_145=y`, `CONFIG_SIMPLEGO_TOR_GENS_150=y`, `CONFIG_SIMPLEGO_TOR_STACKS_133=y`,
  `CONFIG_SIMPLEGO_TOR_TASK_PRIORITY=3`, `# CONFIG_SIMPLEGO_TOR_TAGS_141 is not set`, `# CONFIG_SIMPLEGO_TOR_ZONES_141 is not set`.
  The ELF has the `SG150` rows and `chan_log`. Lab tree at `04a6ad3` (r150a state: `tor-chanmgr` lab.rs, `board_smp.rs` as copied).

Not flashed. Lab features (labels, generation tags) stay off in the archive's default path. The channel-log fix is in the
lab tree's `tor-chanmgr`, which the archive also builds. It takes effect at the next archive.

## Time

15:14 to 16:02 by the PC clock: 48 min of 1 h 30 min.
