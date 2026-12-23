# #167: a stop is seen everywhere

2026-12-23. Branch `feat/phone-30-stops` (draft PR #46) from 1f4fe5b. Desk board COM8 only. No merge, no archive.
Target (Sascha's rule): `stop` and `simplego_tor_stopped` within 2 s in every phase.

**Result:** all 12 measured stops on the desk board ended within 0.92 s, `simplego_tor_stopped` included (target 2 s); 11 of them within 0.48 s.
All 12 wipes passed their check, 11 of them with network changes during the stop, after it and beside the wipe. 0 refused, 0 escapes, region
peak 6,223,752 B. **Open: the regression's `torupdatefull` was asked but never ran (section 4, D).** Not measured on the Phone.

## 1. The four faults

For each: what demonstrably works, the exact difference to the failing run, which state changed.

### Fault 1: a stop not seen for about 590 s

1. **Works:** a stop during the bootstrap itself. It runs in `client::until_stopped`, which looks at the stop every 50 ms.
2. **Difference:** with a directory past valid-until the bootstrap returns, then `timesync::await_consensus(.., 600 s)` waits for a newer
   consensus. That wait stood in a `select!` whose other branch watched only the memory. The stop was looked at between two waits. A stop
   8 to 10 s into the wait explains the Phone's 590 to 592 s (600 s minus the time already waited).
3. **State that changed:** none after the stop, which is the fault: `run.stop` was set, nobody read it, status stayed 0xb (session,
   threads and C tasks alive).

**Cause: proven** by the host test (the wait goes on after the stop without the fix) and by the board cases A (section 4). **Fix:**
`await_consensus` takes the stop flag and runs inside `until_stopped`. At a stop the session leaves like the bootstrap's stop: progress
task aborted, guard state flushed, row `start_stopped`. The sister gap, `sleep(RETRY)` (60 s) between two clock probes, got the same.

### Fault 2: the diff is dropped again and again

1. **Works:** the same diff applies when no stop is set.
2. **Difference:** the process-wide stop flag is set while the session lives on. Every apply looks at it and ends with "stopped".
3. **State that changed:** the flag only. The download loop did not know it: it took "stopped" for a bad answer of the cache, noted a
   failure against that cache and asked the next one.

**Is it only a consequence of fault 1? Partly.** Fault 1 is what gives the loop 590 s to run in. But the loop is a fault of its own: the host
test sets the stop during the first apply and, without the fix, sees **three** applies instead of one. That needs no fault 1.
**Fix:** `tor-dirmgr` asks the stop before every request, after every answer, before every apply and after every retry sleep, and leaves with
`ManagerDropped` (Arti's own "stop working" error). An error made by a stop is no longer held against a cache. No consensus or signature rule
changed; a stop only ends work.

**A new start never inherits the old stop.** Two gaps were found by reading: `STOP_LOAD` stayed set for a start without a preload, and a start or
preload cleared the flags while the old session was still ending. `clear_stop()` now waits up to 2 s for the old run to end, and the start
returns -1 if it has not; only then are the flags cleared.

### Fault 3: a stop in the first seconds of the stored directory

1. **Works:** a stop 15 s into `dir_stored` (Phone: 0.20 s). That is the second read of the consensus, which already looked at the stop for
   every relay.
2. **Difference:** the first read (digests over the whole text) and, after the second, the certificates, the compact rows and the
   microdescriptors did not look. The load runs synchronously inside one poll of the bootstrap, so `until_stopped` cannot look either.
3. **State that changed:** the position in the load, nothing else. The Phone's times fall with the point of the stop and end where the second
   read begins.

**Measured on the desk board in earlier captures (work without a look):**

| Stretch | Desk | Desk, #115 load | Now between two looks |
| --- | --- | --- | --- |
| Index of the slot, read in one piece | part of the load's start | | 32 KiB |
| First read of the consensus | 7.8 s | 32 to 36 s | one line |
| Certificates (Phone: 2.5 s in `dir_certs`) | 0.91 to 0.98 s | | one certificate |
| Compact rows | 2.1 s | 6.9 to 7.2 s | one row |
| Microdescriptors from the cache | after the rows | | one document |

**Cause: proven** for the first read (host test: without the fix 3,596,003 B are read after the stop, with it at most 4,096 B) and for the
compact rows. For the Phone's single 2.5 s in `dir_certs` the certificates and rows are the only stretches without a look at that point; it was not
reproduced, so that one stays **not proven**.

### Fault 4: the link row after a stop

1. **Works:** a link change while Tor runs, and a wipe without a link change.
2. **Difference:** `sgtor_service_link` built its row (JSON) and copied the status text in Tor's heap, which is the region, from the
   network task. The wipe zeroes the free blocks and then checks them; a block taken or freed in between makes the check fail.
3. **State that changed:** free blocks of the region during the wipe.

**Cause: the mechanism is proven** on the host (allocations after a stop without the fix, none with it; a wipe beside a call without the fix).
That it was this row in the Phone's one failed check fits its time but was **not reproduced**. **Fix:** one gate word outside the region
(`p4-tor/src/stopped.rs`). From the stop to the next start a link change only stores the link state; the next start applies it. While a
wipe runs no call may enter, and a wipe does not begin while a call is in flight.

| Device call after a stop | Before | Now |
| --- | --- | --- |
| `simplego_tor_network_changed` | row and status copy in the region | state kept, no allocation |
| `sgtor_status` (every poll) | copied its text in the region | read in place |
| `sgtor_open` | allocated, then refused | refused first (`NOT_READY`) |
| `sgtor_close`, `sgtor_shutdown` | freed, also beside a wipe | still free the stream's blocks, but wait for a running wipe |
| `sgtor_new_circuits`, report, release of the start memory, clock part of the status | used the region | refused or skipped after a stop |

New additive bit: `SG_TOR_RUN_CALL` (0x10) in `simplego_tor_stopped_t.running`: a device call is still inside Tor.

### Small: `tor_threads_alive`

The static list of 64 tasks is gone. Each call takes its own list from the device heap (not the region). If the list cannot be taken, one
thread counts as alive, so "unknown" is never "stopped". Host test with 70 tasks: the old code reports 0 and the wipe runs.

## 2. Audit: every wait between start and READY, and after

"Looks" is how the place sees a stop. Times are the longest ones known; (e) marks an estimate from reading the code.

| Place | Longest before | Looks now |
| --- | --- | --- |
| `await_consensus` | 600 s | every 50 ms |
| `sleep(RETRY)` between clock probes | 60 s | every 50 ms |
| card permits (`take_global`) | 120 s | every 50 ms |
| join of the load thread before the client is built | 32 s under load (e) | every 50 ms, load ends itself |
| `early_wait` for the slot's index | seconds (e) | every 50 ms |
| `wait_preload`, `microdescs_take` | as long as the load | every 50 ms |
| join of the save at the session's end | behind other blocking jobs | polled every 10 ms; the save has its own looks (#160) |
| first read, certificates, compact rows, microdescriptors | see fault 3 | per line, certificate, row, document |
| download, retry sleeps, apply | endless while the session lived | before and after each step |
| body reader of a download | one body (e) | every block |
| store's deflate | one text (e) | every chunk |
| bootstrap, clock probes, link wait (60 s), circuits | seen already | every 50 ms, or dropped with the runtime |
| READY loop | seen already | every 50 ms |
| save, consensus diff, xz/zstd card files | seen already | #160, #161 |

**Not changed; no look inside, judged below 2 s on the desk, not measured on the Phone:**

| Place | Why it stays | Estimate |
| --- | --- | --- |
| signature check of one consensus (up to 9 RSA checks in one stretch) | stock security check, left untouched | under 1 s (certificates with 2 RSA each take 0.9 s for all) |
| building the microdescriptor state (row sort, previous directory, HSDir rings) | one stock call | under 1 s (e) |
| parse of one downloaded microdescriptor batch (at most 500) | one stock parse call | about 1 s (e), more under load |
| parse of a consensus held in RAM | only without a card; about 12.5 s | **longer than 2 s, not used on Phone or desk with a card** |
| `sgtor_start_cancel` waiting for the load thread | ignores its `timeout_ms`; the load now ends itself | under 0.5 s |

## 3. Host tests

| Test | Fault | Without the fix |
| --- | --- | --- |
| `stop_ends_the_wait_for_a_consensus` | 1 | FAIL: still waiting 8,003 ms later (the test's limit); with it 48 ms |
| `every_await_of_the_session_sees_a_stop` (reads the service's source) | 1 | FAIL: `sleep(RETRY)`, `spawn_blocking(snap.join())` |
| `stop_ends_the_downloads_167` | 2 | FAIL: 3 applies instead of 1 |
| `stop_ends_the_first_read_of_the_consensus` | 3 | FAIL: 3,596,003 B read after the stop |
| `a_plain_stop_ends_the_load_of_the_stored_directory` | 3 | FAIL: the directory was still loaded |
| `stop_ends_the_import_167` | 3 | FAIL: the import ran to its end |
| `after_a_stop_the_devices_calls_leave_the_heap_alone` | 4 | FAIL |
| `a_wipe_and_the_devices_calls_exclude_each_other` | 4 | FAIL: a wipe beside a call |
| `test_tasks_167.c` | small | FAIL: 6 of 11 checks (70 tasks read as 0, the wipe ran) |
| `stop_ends_the_wait_for_the_index` | 1 | not shown: the old function had no stop to pass |

The proof ran on a copy of the lab with only the fixes taken out.

| Suite (with the fixes) | Result |
| --- | --- |
| tor-dirmgr lib | 68 passed, plus `stop_ends_the_downloads_167` alone |
| tor-netdir lib | 37 passed, plus `stop_ends_the_import_167` alone |
| tor-dirclient lib | 33 passed, 1 ignored |
| p4-tor stop and save regressions (13 test files, `stop_167` among them) | all passed |
| p4-tor `md_123`, `compact_118`, `refresh_121`, `stream_120` (`host-compact`) | all passed |
| C component suite (`host_region/run.sh`) | exit 0 |

First attempts that failed for reasons outside the code: `refresh_121` and `stream_120` without the variable naming the private directory copy
(both passed once it was set; the same gap made `refresh_121` fail in #163), and a set of tests that did not compile with the wrong features
(run again with the right ones).

## 4. Board, image r167a

App SHA-256 `68f14e15ecc4c81648066243f63b6f7d8a1464ff4c7a5a12e94d8fd72660449b`, ELF
`f88b0dad56dac8a5055b4055ed367bde458500df9bd35ef9ede765ab6d266d32`. Lab image; the build line is #163's. 3 boots (all booked and expected), no
panic, no unexpected boot. Starts: 1 cold (of 2), 12 warm (of 12). Stops are the Phone's (`sgtor_start_cancel`), made at a set moment by the new lab
console command `torstopcase`; the last one is `torarenastop`.

| Run | Phase | Load | Stop (ms) | `tor_stopped` (ms) | Wipe check |
| --- | --- | --- | --- | --- | --- |
| B | `dir_stored` + 1 s | off | 334 | 351 | pass |
| B | `dir_stored` + 3 s | off | 305 | 318 | pass |
| B | `dir_stored` + 6 s | off | 304 | 317 | pass |
| B | `dir_stored` + 10 s | off | 309 | 322 | pass |
| B | `dir_stored` + 1 s | #115 | 427 | 438 | pass |
| B | `dir_stored` + 3 s | #115 | 425 | 437 | pass |
| B | `dir_stored` + 6 s | #115 | 465 | 476 | pass |
| B | `dir_stored` + 10 s | #115 | 393 | 426 | pass |
| A1 | waiting for the consensus, link down | off | 295 | 308 | pass |
| A2 | waiting for the consensus, link down | off | 262 | 275 | pass |
| A3 | waiting for the consensus, link back for 37 s | off | 391 | 401 | pass |
| D | READY | off | 913 | 921 | pass |

**The directory** on the card was past valid-until and still accepted: the bootstrap finished on it and the clock then refused it with
`outside_consensus`, the Phone's situation. The row `start_stopped` names the place `consensus` in all three A runs. The card's files did not change over
A and B (same slot sizes; no save ran), so nothing had to be put back.

**A, link back after the stop:** the script meant A3 for this. Its wait missed the row `bootstrapped` (cut in the capture), so A3's stop came 37 s
after the link was back instead of 40 s before. A1 and A2 cover the case: the link came back 50.5 s after the stop and Tor was watched for about 25 s
more. No request, no body, no apply followed. "Diff didn't apply" appears in no capture.

**C, network changes:** the 11 stops of A and B each had one change during the stop, one after it and 10,231 to 26,624 changes beside the wipe. The
wipe's check passed 11 times (`not_wiped` 0, `intact` 1).

**D, regression:**

| Step | Result |
| --- | --- |
| Cold start | READY 105.5 s after `torgo` |
| Its save | complete, generation 1, slot 33.0 s, compact rows 5.0 s |
| Warm start from it | READY 31 s after the start |
| Stop, wipe, start in the same boot | 10 cycles (five asked for) |
| Region peak | 6,223,752 B (limit 8,000,000), refused 0, escapes 0 |
| `torupdatefull` | **INCONCLUSIVE: not run** |

`torupdatefull` came 520 s into the boot. The cold start had ended 7 microdescriptors short, so its work never counted as finished and #153's hold
kept the refresh waiting (at most 300 s). The script stopped Tor after 203 s: `refresh_held` reads `[1, 203725, 0]`. This is older behaviour, not
#167's: in #162 (C1162, 10 short) the download began 300.7 s after the request. One more warm start would settle it, but the budget of 12 was used
up. What stands for the refresh until then: `refresh_121`, `stream_120` and the end of `stop_ends_the_downloads_167` on the host.

## 5. Deviations and housekeeping

- The private directory copy was taken **after** the first start, not before it: the card can only be copied by a running image, and this image starts
  Tor by itself. That start was stopped 1 s into reading, and nothing is written before READY.
- D:/SimpleGo: with Sascha's approval in this session, used as toolchain only (ESP-IDF, its tools and Python, the Rust toolchain). Nothing else there
  was opened.
- COM8 is back on r113a with `--hold`. COM14 not touched. No eFuse, Secure Boot, flash encryption or erase-flash action.
- Lab change: `lab/lab167.patch` (lab commit 0a02d65).
- Not covered: the Phone itself (core 0, priority 2, slower card), the Phone's single 2.5 s in `dir_certs`, the unchanged places of section 2.

- Backup in `backup-2026-12-23` (private): bundle of all refs of the lab, verified and restored into an empty repository; the patch of uncommitted
  changes is empty because everything was committed; small untracked sources in an archive beside it.
- Build output of this run deleted (about 6 GB); r167a's `.bin`, `.elf`, bootloader, partition table and sdkconfig are kept.
