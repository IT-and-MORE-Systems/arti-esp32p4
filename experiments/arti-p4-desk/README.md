# The desk messenger: one headless image (#092, LAB ONLY)

One firmware for the Waveshare ESP32-P4: the SimpleGo core (read only, pinned at
`5232f3f`, from addendum 2 at `b329744` of `fix/phone-18t-core`) in `TOR_STRICT` with the Arti Tor transport, the board's Ethernet as the
only uplink, and a wall clock that Tor establishes without the PC.
[Assignment #092](../../docs/engineering/092-desk-headless.md),
[results #093](../../docs/engineering/093-desk-headless-results.md);
[assignment #094](../../docs/engineering/094-desk-b329744.md),
[results #094](../../docs/engineering/094-desk-b329744-results.md);
[assignment #095](../../docs/engineering/095-home-relay-onion.md),
[results #095](../../docs/engineering/095-home-relay-onion-results.md).

After power on nothing comes from the PC: no run record, no time, no Wi-Fi
credentials (none are built in; neither `esp_wifi` nor `esp_hosted` is linked and the
C6 radio is held in reset). The image combines the device apps of #086 (core and Tor
transport), #088 (Ethernet) and #090 (clock).

## Parts

| Path | What it is |
| --- | --- |
| [`components/simplego_tor`](../../components/simplego_tor) | The Tor transport. `rust/board_smp.rs` is the desk session: clock, bootstrap, readiness, snapshots, re-estimate. `sg_transport_tor.c` hands the clock to libc and the core (`simplego_tor_clock_set`). |
| `lab/lab092.patch` | The Arti lab (`D:/t82`) against its #090 state (commit "lab090 state (start of #092)", the working tree of `lab090.patch`). Apply with `git apply --ignore-whitespace`. |
| `lab/lab096.patch` | #096: on top of `lab092.patch` (commit "lab092 state (start of #096)"): counts for the status (multi-hop circuits built, open general circuits, usable primary Guards) and dropping a preloaded directory unused. |
| `lab/lab097.patch` | #097: on top of `lab096.patch` (commit "lab096 state (start of #097)"): timing probes (`lab_prof`), the crypto-engine switch with known-answer vectors (`lab_hw`), the stored directory parsed ahead (`lab_pre`, `dirflash` parse ahead, late preload). |
| `lab/lab098.patch` | #098: on top of `lab097.patch` (commit "lab097 state (start of #098)"): the stored consensus's SHA3 on a second thread during its parse (host test `p4-tor/tests/sha3_098.rs`), thread priorities of the parse ahead. |
| `lab/lab099.patch` | #099: on top of `lab098.patch` (commit "lab098 state (start of #099)"): request and round timing (`lab_prof::req`, `event`), directory responses applied as they arrive (`set_stream_apply`), LZMA decoded while it arrives (`set_stream_xz`; host test `p4-tor/tests/xz_099.rs`). |
| `lab/lab100.patch` | #100: on top of `lab099.patch` (commit "lab099 state (start of #100)"): the device's floor for Arti's downloads (`set_consensus_floor`, bounded refusals, tor-dirmgr state tests), the Guard round with immediate fallback replacements (`timesync::guard_round`), tor-circmgr builds without onion-service paths. |
| `lab/lab109.patch`, `lab/lzma-rs-lab109.patch` | #109: on top of `lab108.patch` (commit "lab108 state (start of #109)"): the store's texts deflated in RAM; the `.xz` dictionary limit in the vendored lzma-rs. |
| `lab/lab122.patch`, `lab/lzma-rs-lab122.patch` | #122: on top of "lab121 state (r121a)": the consensus body decoded into a card file (`tor-dirclient` `lab_card`, the window `lzma_decompress_to_pages`), aligned 64 KiB card buffers with card timers, the compact check decides first, host test `p4-tor/tests/cold_122.rs`, the side-by-side's cold case. Console `cardbench`, `sdformat16` (desk C). Runners `series122.py`, `sum122.py`. |
| `lab/build-desk.ps1`, `lab/export-patch.sh` | Build the Tor archive and the image; write the patches (`export-patch.sh LAB OUT 096` to `100`). |
| `device/` | The headless app (ESP-IDF 6.1.1): Ethernet, the core, the serial console, memory rows, lwIP counters (`netcount.c`), the flash owner, the resolver guard. |
| `run096.py` | #096: phase timing of one start (`install`, `warm`, `cold`) and the table; #097: `ask` sends console lines to the running board. |
| `prof097.py` | #097: the warm-start profile, crypto check and the core's relay timing of a run, from its private capture. |
| `run092.py`, `board092.py` | COM8 runner (scenarios `warm`, `cold`, `power`, `c2`, `soak`; #094 onion only: `c2o`, `soako`) and flash checks. |
| `probe094.py` | #094: TCP to one of our relays through an exit of the PC's Tor, one exit connection per probe. |
| `probe095.py` | #095: TLS to the home relay's onion address (or `--target dns`, through one exit) with the CA fingerprint checked. |
| `stock092.py` | TCP connects per start of stock Arti 2.9.0 on the PC, warm and cold. |
| `summarize092.py`, `privacy092.py` | Public summary of the runs; privacy check before every push. |
| `evidence/` | Public results: numbers, fixed names, hashes. |

## The fixes of #091 (lab092.patch)

| Fix | What changed | Where |
| --- | --- | --- |
| A1 floor and snapshot | The stored floor rises only with the snapshot that holds the consensus (`maybe_save`); `await_consensus` raises it in memory only. Every newer consensus is saved, the one fetched at bootstrap too (the loaded slot no longer counts as a save). | `p4-tor` `warm.rs`, `timesync.rs`, `board_smp.rs` |
| A2 fewer probe connections | Warm start: the client's managers are constructed without bootstrapping (`TorClient::lab_construct`), on a runtime whose wall clock is the floor until the estimate is accepted. Its own channel manager opens the channels to the stored primary Guards (`lab_primary_guard_targets`, Arti's selection); their authenticated `ClockSkew` are the samples and the channels stay open for Arti. Fallback directories are added only while sources are missing for three (two more after a disagreement) and closed again. Cold start: the #090 probe of five fallbacks. | `arti-client` `client.rs`, `tor-guardmgr`, `p4-tor` `live.rs`, `timesync.rs` |
| A3 re-estimate | `tor-chanmgr` records every verified client channel: identities, Arti's authenticated `ClockSkew`, and an (Instant, wall clock) pair taken together after the handshake. Every 3 h the clock takes the channels still open and those opened since the last estimate, newest per relay, and applies the start rule (three distinct relays, median, strict majority within 30 s, not below the floor). An accepted correction is slewed at 500 ppm; more than 30 s, a disagreement or too few relays keep the clock and are logged (`clock_reestimate`). | `tor-chanmgr` `lab.rs`, `p4-tor` `clock.rs`, `timesync.rs`; tests `clock092.rs` |
| A4 parse off the executor | A downloaded consensus is parsed on a blocking task (`Blocking::spawn_blocking`) by Arti's own parse function; `add_from_download` takes that parse for the very same text. The update row reports the parse time and the watcher's lateness while it runs. A consensus loaded from flash at start is still parsed inline (synchronous load path). | `tor-dirmgr` `state.rs`, `bootstrap.rs`; `p4-tor` `board.rs` |

Unchanged: certificate, consensus and signature checks, path rules, Guards,
vanguards-lite, padding and the transport's exit retries (three exits per open, as C
tor's `MAX_RESOLVE_FAILURES`). There is no direct path.

## Build and COM8

```powershell
git -C D:/t82 apply --ignore-whitespace experiments/arti-p4-desk/lab/lab092.patch
powershell -File experiments/arti-p4-desk/lab/build-desk.ps1     # D:/t92/desk/build
python run092.py PRIVATE backup | stage LABEL D:/t92/desk/build | install LABEL
python run092.py PRIVATE run LABEL warm|cold|power|c2|soak RUN
python stock092.py D:/t88/target-stock/release/arti.exe WORKDIR cold|warm OUT.json
python summarize092.py PRIVATE evidence/runs-092.json STOCK.json ...
python privacy092.py PRIVATE_092 PRIVATE_090 PRIVATE_088 PRIVATE_086 D:/t92/stock
```

`build-desk.ps1 [-SimpleGo DIR -Core REV -Out DIR]` checks the IDF revision and that the
SimpleGo clone is clean at the given revision (`5232f3f`, or `b329744` in `D:/t92/simplego`), copies `components/simplego_tor/rust` into the lab's `p4-tor/src/sgtor`, and
fails if any Wi-Fi symbol is linked. The relay of the core's queues comes from a
private sdkconfig fragment, by path only. `install` writes the partition table (0x8000)
and the app (0x10000) only; the headless image boots and starts Tor after the reset, so
the runner books that as a board bootstrap.

Console lines (UART0, 115200): the core's test commands (`invite`, `link`, `join`,
`msg`, ...; on `b329744` also `tt count`) and `torcheck`, `report`, `clock`, `reest`,
`torcold`, `mem`, `contacts`, `net`, `linkloss N` (the PHY in IEEE power down for N s: a
link loss in software, the board's ports are PoE).

With `b329744` the app calls `sg_profile_boot()` after NVS (the first boot moves the core's
plaintext state into the key store; a locked store stops a headless desk), adds the core's
`sg_mem` component, and registers Arti again after `simplego_core_init()`, which in a test
build (`CONFIG_SIMPLEGO_TEST_TRANSPORT`, needed for `tt count`) registers its own test
transport. The image still builds against `5232f3f`. Rows: `SG92` (app), `SG82` (Tor), `SG88` (lwIP), `SG27` (boot). Invitation links
appear only as `SG92 LINK` in the private capture; message texts never (length and a
64-bit FNV-1a hash only).

## #094: connection budget and onion only

The Tor transport counts every exit try (each of the up to three tries of an open):
at most 6 per 10 min (`EXIT_BUDGET`, `EXIT_WINDOW` in `rust/arti.rs`), refused
locally above that (`ERR_IO`, so the core backs off). Two exit tries in a row that
fail after at least 8 s (Arti's stream timeout is 10 s: a TCP handshake that does not
complete at the exit) switch the exit path off at once, without a further try; later
exit opens are refused locally (`ERR_UNREACHABLE`). Onion opens are not affected.
Console: `exitpath` (status), `exitpath on`, `exitpath off`; rows `exit_try` and
`exit_path`.

`build-desk.ps1 -Relay relay-onion.defaults -ExitOff -Out DIR` builds the onion-only
image: the core's test relay is our onion relay by its onion address (RAM only, as
every test relay build; the core ignores `ERR AUTH` on the old queues in such a
build), and the exit path is off from the start. The runner's `c2o` and `soako`
scenarios then use new contacts F (the board joins) and G (the board invites, the
CLI joins) and start the PC's Tor with `OnionTrafficOnly`, so the PC makes no exit
connection either; CLIs A and B are not started.

## #095: the home relay by its onion address

Same mechanism as #094 with the private fragment `relay-home-onion.defaults` (in the
#095 private folder, `-Private`). Runner options for the onion scenarios: `--relays FILE`
(a relay list whose `onion` entry is used), `--pair H,I` (contact keys), `--hours`,
`--loss-min`; scenario `attach` exchanges once with each of the pair on the running
board, without a reset (no bootstrap).

## #096: the Tor status for the screens

`components/simplego_tor/include/simplego_tor_status.h` (beside the frozen transport API
v1): phases from power on to ready and afterwards, a PUBLIC and an UNLOCKED snapshot, a
callback for phase changes. `rust/status.rs` keeps the session's raw state,
`sg_tor_status.c` derives the phase every 100 ms and rounds. Checks:
`python -m unittest components/simplego_tor/test/test_status_header.py` (field and
function lists, sizes, names) and the host tests `status_text_*` in `rust/tests.rs`
(`cargo test --release -p p4-tor --features host,durable --test sgtor` in the lab, with
tests.rs copied to `p4-tor/tests/sgtor.rs`).

Console: `torstatus` (PUBLIC and UNLOCKED as one `SG96` row), `torphases` (the phase
changes since boot with their times, for a capture that missed the first seconds),
`torcolddir` (stop Tor, restart once in software with the stored directory ignored and
the RTC not kept; tor_state and tor_dir stay as they are). Every phase change is also
an `SG96 {"event":"phase",...}` row. Timing:

```powershell
python -B run096.py PRIVATE time LABEL RUN install|warm|cold
python -B run096.py PRIVATE table RUN1 RUN2 RUN3
```

## #097: a faster warm start

At boot the app starts the flash owner and `sgtor_lab_preload` (sg_transport_tor.c): on an
idle-priority thread the crypto engines are checked (a short known-answer set) and turned on,
then the stored directory is loaded, the consensus parsed (Arti's own function) and the
microdescriptors parsed and hashed on a second thread. The session waits only for the clock's
floor; Arti's cache path takes the parsed results and still checks certificates, signatures,
lifetime and every microdescriptor digest. Console: `torprof` (time per part of the directory
work, `SG82 {"event":"prof"}`), `torhw` (every known-answer vector through the engines and
their timing). Host tests of the vectors: `cargo test --release -p tor-llcrypto --lib lab_hw`
in the lab.

```powershell
python -B run096.py PRIVATE ask LABEL RUN torhw torprof
python -B prof097.py PRIVATE/runs/RUN
```


## #098: from Tor ready to the relay online

After the core loaded, the app gives the Tor side the home relay it opens first
(`sgtor_lab_set_warmup`: onion host, port, keyHash; nothing is printed). At READY the Tor side
opens one stream with exactly the core's isolation (keyHash, MAIN, no slot) and closes it; Arti
keeps that rendezvous circuit, and the core's own open joins it (`SG82 {"event":"warmup"}`,
stream rows carry `at`, ms since boot). The app prints both clocks at boot
(`SG98 {"event":"clocks"}`): the core's log clock counts from the CPU reset, about 2.1 s ahead;
`prof097.py` puts the core's lines on the timer's time line with it.

## #099: a faster cold start

The session turns on two lab switches before the bootstrap: each directory response is applied
as it arrives (the requests run in a task of their own, exactly as Arti launches them;
microdescriptors are parsed and hashed on a blocking thread; a usable directory is reported at
once), and an LZMA consensus is decoded on an idle-priority thread while it arrives. The desk
image's TCP window is 65,535 bytes (no window scaling). The `prof` row now carries every
directory request (`reqs`: kind, encoding, status, start, headers, body and decoding time,
bytes) and the rounds (`events`); `prof097.py` sums them per kind (`download`).

## #100: recovering from a stale consensus and a slow clock probe

The session gives the trusted clock's floor to Arti's directory manager: a downloaded consensus
below it is refused as from a bad cache, and Arti asks another (at most 3 times, then the
device's own check decides as before). The warm-start clock probe replaces a failed or slow
Guard at once with a built-in fallback (at most 4). Lab restarts: `torprobefail` (the first
Guard counts as failed, not contacted) and `torstaletest` (a cold start in which only Arti's
floor is the current time); `run096.py time LABEL RUN probefail|staletest`. tor-dirmgr's own
tests run in the lab: `cargo test --release -p tor-dirmgr --features "lab-compact-cache rusqlite/bundled" --lib`.

## #101: core Phone 19b and the outside leak check

Built with `-SimpleGo` pointing to a checkout of core `2b814e1` (feat/phone-19b-batch-sub; its
wolfssl submodule initialised) and `-Core 2b814e1`. The desk app shows the core's `SUB` lines
(INFO) and prints one private row with its LAN address and gateway for the capture filter.
`leak101.py CAPTURE HOSTS RELAYS` classifies an outside capture of the board (pcap or pcapng,
Ethernet) and prints counts only; the capture, the hosts file and the relay list (host-warm
`P4TOR_RELAY_ADDRS`) stay private.

## #102: the memory budget

The `mem` row is followed by `SG102 mem2` (PSRAM and internal heap totals, the core's tracked heap
when its `CONFIG_SG_MEM_TRACK` is on) and `SG82 mem_tor` (Rust heap, the archive's C heap, large
blocks live now, the 10 largest blocks live at the peak with the session step they were made in;
`lab102.patch`, `alloc.rs`). `SG102 stacks` lists every task's lowest free stack, PSRAM or
internal, and priority (every 60 s and on the console `stacks`). Console `torupdate` and
`torupdatefull` start a directory update now. Runner: `run092.py run LABEL soako RUN --attach`
(no reset) and `--at "5:torupdate,15:torupdatefull"`. `mem102.py PRIVATE/runs/RUN` sums a run.

## #103: a smaller start, a start ceiling, pluggable directory slots

`lab103.patch` (against "lab102 state (start of #103)"): directory slot format v4 (microdescriptors
deflated in blocks of 64 KiB raw, inflated per block on access; v3 still read), the file store
(`FileSlots`: `slot0.bin` and `slot1.bin` in a folder, header written last and synced) and the
empty store (`NoSlots`: memory only), the microdescriptors parsed ahead in one exact vector, and
the start ceiling in the allocator. Component: `sgtor_set_start_ceiling(bytes)` (a crossing stops
the start with BLOCKED reason 6, memory), `sgtor_release_start_memory()` (also run at Tor ready;
row `start_memory_released`), `sgtor_lab_dir_store(0 flash | 1 /sdcard/tor | 2 memory)`. The desk
app probes the microSD slot on every boot (`sdcard.c`, row `SG103 sd`). Console: `torstoresd`
(restart with the slots on the card, memory only if no card), `torceil warm|cold MB` (restart
with a start ceiling), `torrelease`. Runner: `run096.py time LABEL RUN storesd|ceilwarm|ceilcold
--mb N`. Host test: `cargo test --release -p p4-tor --features host,durable --test store_103`.

## #104: the microSD card

`sdcard.c` mounts SDMMC slot 0 (the #103 image used the IDF default, slot 1) and adds console
commands: `sdinfo`, `sdformat` (FAT32, one partition), `sdspeed` (4 MiB in 32 KiB blocks),
`sdseed` (copies the two flash directory slots into `/sdcard/tor`), `sdls`. A card without a file
system, or without the marker `/sdcard/tor104.go`, holds the start before Tor for up to 15 min;
`torgo` or `torgo sd` goes on (the latter with the slots on the card). Runner:
`run096.py card LABEL RUN sdinfo|sdformat|sdspeed|sdseed|sdls`, `run096.py time LABEL RUN sdgo`.

## #105: the Phone package, simulated lending

The desk image keeps the laboratory hooks (p4-tor feature `lab`, `build-desk.ps1`) and its own
platform layer (`CONFIG_SIMPLEGO_TOR_PLATFORM=n`); the directory is on the SD card. `lendsim.c`
simulates SimpleGo Phone's block lending (9,437,184 bytes in PSRAM, zeroed on return):
`torreclaimat MS` restarts with the block lent and asks for it back MS ms after boot, then lends it
again 5 s after it came back; `lendreclaim`, `lendagain` on the running board. Rows: `SG105`. Runner:
`run096.py time LABEL RUN reclaim --mb MS`. The Phone build of the package is
`experiments/phone-package` (archive build and link check). Console `tornewcirc` calls `sgtor_new_circuits()` (its board run is open).

## #106: the PSRAM gap

`lab106.patch`: Arti's download loop goes on from the state its cache load ended in (no second load
of the stored consensus; `set_continue_after_load(false)` restores it), the router list is reserved
once, and `client::until_stopped` ends the start at once on a stop. `build-desk.ps1 -NoXip` builds the
image with code executed from flash (`device/sdkconfig.noxip`). Console `torfit warm|cold KB`
restarts with PSRAM cut to KB plus 1.5 MB for the rest of the device and the start ceiling at KB.
Runner: `run096.py time LABEL RUN fitwarm|fitcold --mb KB`. Host twin: `P4TOR_SECOND_LOAD=1`,
`P4TOR_STOP_MS=N`.

## #107: the fit test again

`lab107.patch`: `dirflash::stop_load_and_wait` ends the boot-time load and the parse-ahead thread
before BLOCKED or a cancel frees the start's memory. Console `torcancelat MS` cancels the running
start MS after boot (`SG107` rows: asked, returned, memory back); `torfit warm|cold KB [MARGIN_KB]`.
Opening COM8 right after a flash resets the board once more: count two boots for an install.

## #108: the lend path is withdrawn

`lendsim.c`, `torreclaimat`, `lendreclaim` and the runner's `reclaim` kind are removed (the #105 text
above is history). `lendagain` is now `torstart`. `lab108.patch` removes the lent-block arena, the
download buffer hook, the host twin's `P4TOR_LEND` and `lend_105`.

## #109: the store's texts deflated in RAM

`lab109.patch` (against "lab108 state (start of #109)"): `tor-dirmgr` `storage/lab_pack.rs` keeps the
texts the store holds until the first save deflated in RAM. Microdescriptors go into blocks of at most
64 KiB raw, which a worker thread (`dirpack`, 96 KiB stack while it runs) deflates once full; the
consensus is deflated as one stream. Readers get the inflated text and the usual checks; the slot
writer copies a deflated consensus stream as it is. On by default. Lab switch `sgtor_lab_pack(level)`
(0 off, 1 to 9), desk console `torpack off|on|N` (from the next boot on; kept across software
restarts), host twin `P4TOR_PACK=0|N`; `P4TOR_MD_PAR=N` sets the microdescriptor requests in flight
(measurement only). The resource rows carry `pack` (raw in, deflated out, jobs, worker ms, waiting,
waiting peak, left raw, threads); `start_stages` at ready carries the directory stage log of the start.
`lzma-rs-lab109.patch` (the vendored lzma-rs in `p4-deps`, which the lab patches leave out): the `.xz`
branch's dictionary limit. Runner: the fit runs as before (`run096.py time LABEL RUN fitcold --mb KB
--margin KB`); the XIP-off image needs `--margin 6144` (t109c1 aborted with 3072).
`cold109.py PRIVATE/runs/RUN` sums a start (result, phase peaks, pack counters, first save);
`attach109.py PRIVATE LABEL RUN MINUTES` listens to the running board until its next directory save.

## #110: the warm start from an old stored directory

`lab110.patch` (against "lab109 state (start of #110)"): the state the download loop goes on from
after the cache load (#106) gets the directory in use as its previous directory, as Arti's own first
state of the loop does, so the next consensus reuses the parsed microdescriptors
(`fill_from_previous_netdir`) instead of loading and parsing all of them again
(`set_prev_after_load`, host twin `P4TOR_PREV=0` to turn it off); the loop waits for the store's
deflate of a new consensus before the state advances (`set_pack_before_advance`, `P4TOR_PACKWAIT=0`;
directory stage `packed`); the store's microdescriptor index is 16 maps (`MdIndex`). Host twin:
`P4TOR_SITE_MIN=BYTES` records the site of every block of at least BYTES (with `P4TOR_BIG_SITES=1`),
and after the quiet minute it prints the refresh's stage log (`STAGES_END`), its peak blocks
(`PEAKTOP_END`, `PEAKLIVE`) and the large blocks made since ready (`SITE_END`).
`attach110.py PRIVATE LABEL RUN MINUTES [--nudge-after S]` listens to the running board until its
directory watcher reports an update (`update` row), sending `torupdate` once after S seconds if none
came by then.

## #111: the overnight warm start on the board

`warm111.py PRIVATE LABEL RUN`, run right after a bootloader hold (`esptool chip-id --after
no-reset`, at least 3 hours): one warm start from the then old stored directory, captured until
READY and until the refresh has replaced it. It tries `torfit` for the start ceiling only if the
first boot cannot have asked for directory documents yet; otherwise it measures that boot as it is.
Results: [#111](../../docs/engineering/111-overnight-warm-results.md).

## #112: a fragmented heap, a failing console, thread names

`lab112.patch` and `lzma-rs-lab112.patch` (against "lab110 state (start of #112)"): requests of 1 MiB or
more are checked against the largest free PSRAM block and refused (the start ends BLOCKED, memory), the
allocator's `realloc` is the heap's own (a shrink stays in place), the router list grows fallibly, the
parse ahead runs in batches, the deflated consensus is held in 128 KiB chunks, the stock LZMA window in
64 KiB pages, long directory loops yield every 200 ms, Tor's threads are named, and a second provisioning
in one boot opens the state it made. Lab (desk app, `lab112.c`): `torphone warm|cold KB` (the Phone's
fragmented PSRAM: 16.5 MB free, no block above 2 MB, and the start ceiling), `torphone release`,
`build-desk.ps1 -PhoneHeapKB KB` (every power-on or external reset pinned), `torstderr` (fd 2 fails with
EIO, then every Rust print path), `toryield` (idle gaps per core with the task that held the core, the
Tor side's longest stretch), `torrestart` (stop and start without a reboot). Runner:
`run096.py time LABEL RUN phonewarm|phonecold --mb KB`, `phoneinstall`, `run096.py listen LABEL RUN SECS
[LINES]`; `sum112.py PRIVATE/runs/RUN`. Host twin: `P4TOR_LARGEST=BYTES`. Results:
[#112](../../docs/engineering/112-phone-robust-results.md).

## #115: the download under a display-like load

`lab115.patch` (against "lab114.1 state (start of #115)"): the progress-based body timeout in
tor-dirclient (`read_and_decompress`: at least 16 KiB per 20 s, 300 s in all; lab switch
`set_fixed_timeout` for stock Arti's 60 s), a consensus body's timeline (`lab::trace`, recorded only in the
lab image), and the host test `progress_timeout_115`. In the component: the runtime's workers and the
decoder at `SIMPLEGO_TOR_RUNTIME_PRIORITY` / `SIMPLEGO_TOR_DECODE_PRIORITY` (`sg_tor_threads.c`; they ran at
the idle priority before). Desk app only (`lab115.c`): `dispload on LV_US DRAW_US | off` (tasks at priority 4
and 3 drawing a 480 x 800 frame through PSRAM), `cpusample on|off` (CPU per task group, Tor's runtime
priority, stack high-water marks, the busiest TCP connection's receive window: `SG115 cpu` rows),
`torstk` (the stack table), `torprio RT DEC FIXED` (also in the boot's hold: priorities and the timeout for
the next start; 255 = Kconfig, 0 = idle). Rows `dl_trace`, `dl_live` (SG82). Summaries:
`sum115.py PRIVATE/runs/RUN`, `budget114.py`. Results: [#115](../../docs/engineering/115-load-download-results.md).

## #116: compact directory design study (host only)

`lab116.patch` (against "lab115 state (end of #115)"): nothing for the board. `p4-tor/src/bin/host-compact.rs`
(feature `host-compact`: `cargo build --release -p p4-tor --bin host-compact --features host-compact`; also
for `i686-pc-windows-msvc` with `-Zbuild-std`): `host-compact SLOTFILE PRIVATE_DIR` exports the newest slot's
texts into the private folder (`dirflash::export_texts`, host feature only), measures stock Arti's NetDir with
the counting allocator, builds the compact form and runs the differential checks (`P4TOR_TRIALS`, default
2000). `lab116/fetch116.py OUTDIR AUTHORITY_HOST:PORT BASE` (one consensus per encoding with Arti's request
bytes, into the private folder), `lab116/window116.py DIR` (smallest LZMA dictionary that decodes, zstd's
declared window), `lab116/lzdist116.py FILE` (every LZMA match's distance). Numbers:
[`evidence/compact-116.json`](evidence/compact-116.json). Design:
[#116](../../docs/engineering/116-compact-directory-design.md).

## #117: compact rows behind NetDir (step 1 of #116)

`lab117.patch` (against "lab116 state (end of #116)", lab commit "lab117 state (end of #117)"): tor-netdir
keeps one compact row per router status and per microdescriptor (`crates/tor-netdir/src/compact.rs`); the
parsed router list and microdescriptors are dropped after conversion. Two lab crates, never in the archive:
`crates/tor-netdir-stock` (stock tor-netdir 0.49.0, unchanged, renamed) and `crates/tor-netdir-sbs` (the
side-by-side test and `sbs-measure DIR`, the host measure of both NetDirs and of tor-dirmgr's copy per
batch). Host suite: `powershell -File lab117/side-by-side.ps1 [-Dir PRIVATE_DIR]` (fails on any difference
and when the private directory copy is missing). `p4-tor` `host-compact` now takes stock's side from
`tor-netdir-stock`. `guard117.py PRIVATE LABEL RUN MINUTES STEP...`: `console114.py`, and on a panic or an
unexpected boot the board is held in the ROM loader at once. Numbers:
[`evidence/compact-117.json`](evidence/compact-117.json). Results:
[#117](../../docs/engineering/117-compact-netdir-results.md).

## #118: the compact store on the SD card

`lab118.patch` (against "lab117 state (end of #117)", lab commits "lab118 state (r118a)" and "lab118 state
(end of #118)"): after a directory save (and once per session when the newest slot lacks one) the store
writes `compactN.bin` next to `slotN.bin`: the microdescriptor rows of the directory in use
(`tor_netdir::NetDir::lab_compact_md_export`, each with the digest its router status lists), bound to the
slot by its number, generation and index digest, with a SHA-256 per 64 KiB block, one over the payload and
a CRC over the header; header invalidated first, header written last, each synced, then read back. At a warm
start `dirflash::load` checks the header and offers the file to tor-dirmgr (`lab_pre::compact_offer`); the
microdescriptor state takes its rows first (`lab_compact_md_import`: a row only for a listed, missing digest;
each block's digest checked before any of its bytes is used); the stored texts fill what is still missing
(the consensus is loaded and checked from its text as before). Nothing is parsed ahead when the file is
offered. Rows: `dir_loaded.loaded.compact` (offered, or why not), `tor_ready.compact_load` (rows taken,
error, missing after, ms), `dir_saved.compact`, `dir_compact_saved`. Switch: `dirflash::COMPACT` (lab).
Host tests: `cargo test --release -p p4-tor --features host,durable --test compact_118` (the file's checks),
the side-by-side suite (`lab117/side-by-side.ps1`) now also compares a directory loaded from the compact
stream (whole, half with the texts after it, refused streams) with stock's. Desk only: received Ethernet
frames are copied into PSRAM (`app.c` `eth_rx_psram`, as the Phone's esp_hosted path does since #083;
`mem2.rx_psram_fail` counts frames left internal; console `ethpsram on|off`, image r118b on, for an A/B) and the status task's stack is in PSRAM
(`CONFIG_SIMPLEGO_TOR_STATUS_STACK_PSRAM=y`, component default off). Upstream tests in the lab:
`cargo test --release -p tor-circmgr --features "hs-common hs-client hs-service vanguards testing" --lib`,
`cargo test --release -p tor-dirmgr --features "lab-compact-cache rusqlite/bundled" --lib`.

## #119: the compact file's keyed MAC

`lab119.patch` (against "lab118 state (end of #118)", lab commits "lab119 state (r119a)" to "lab119 state
(r119d)"): every compact file carries an HMAC-SHA256 under a 32-byte device key (header `SGTCMP19`; the MAC
covers the header with the digest of every block). The key is made from the RNG at the first compact save
(`warm::ensure_compact_key`), stored only in Tor's durable state (`compact_mac_key`, flushed before use) and
loaded after the state opens (`warm::load_compact_key`; row `guards_loaded.compact_key`, presence only). The MAC
is checked at the reader's first read (the load at boot runs before the state is open). Refusals:
`compact: mac`, `compact: no key`, `compact: old format`. The export writes only the table values rows use, each
once (row `dir_saved.compact.tables`: families all / written, policies all / written, table bytes untrimmed /
written). Lab console `compacttamper` (`sgtor_lab_compact_tamper`): flips one byte of a row in each compact
file on the card and recomputes the block digest, payload digest and CRC (the MAC stays); run it with Tor
stopped (`torcancelat 0`), then restart. Host test: `cargo test --release -p p4-tor --features host,durable
--test compact_119`. `console114.py` step `comreset` (first step): after an install with `--hold` the board
waits in the ROM loader and opening the port does not start it; `comreset` books the boot and pulses EN.
`sum119.py PRIVATE/runs/RUN...`: one start's phases and CPU shares (microdescriptor phase, whole start).
Numbers: [`evidence/compact-119.json`](evidence/compact-119.json). Results:
[#119](../../docs/engineering/119-compact-mac-results.md).

**#120 (r120a, r120b; lab `lab/lab120.patch`):** the directory save takes its working memory from the region's
idle text place (`alloc::save_place`; save rows `place`, `waited_text_place`; with a region the save waits only
while a start or refresh holds the text place). A warm start checks and parses the stored consensus from a stream
of the card (`tor_netdir::lab_stream`; row `tor_ready.stream_load`; `dir_loaded.loaded.streamed`). Host tests:
`save_place_120` (features `host,durable`), `stream_120` (feature `host-compact`, `SG_DIR_117` with `dir-copy.bin`
and `consensus-md.txt`), the side-by-side case `check_streamed`. `series120.py PRIVATE PLAN,... RUN,...`: install
with `--hold`, then `console114.py` with the plan's steps; stops and holds the board on a panic, an unexpected boot
or a first boot without READY. `sum120.py PRIVATE/runs/RUN`: per boot READY, region blocks and peak, Tor's heap
outside, C heap, the last `torstk`, the stream load, the save rows, the update rows and the warm / update / rest
windows around `dir_update_asked`. Numbers: [`evidence/stream-120.json`](evidence/stream-120.json). Results:
[#120](../../docs/engineering/120-stream-consensus-results.md).

**#125 (r125a, built, not flashed; lab `lab/lab125.patch` against "lab124 state (r124b)"):** microdescriptor
response bodies through the card (`tor-dirclient` `lab_card::SpoolWriter`/`SpoolFile`, files `mdrN.txt`, one
decode at a time, read back at apply; switch `lab_card::set_md_spool`), the late microdescriptors handed to the
directory in use (`tor-dirmgr` `state.rs` `get_netdir_change`), Tor's card files under two permits
(`lab_card::gate`; `FileSlots` and `MdFile` hold no handle between operations; a diff apply reserves both). Rows
`res.mdspool`, `res.cardfiles`, `dir_saved.cardfiles`. Host tests: `md_spool_125_*` (tor-dirclient, run with
`--test-threads=1`), `late_microdescs_reach_netdir_125` (tor-dirmgr `--lib`), `files_125` (p4-tor,
`host-compact`). Results: [#125](../../docs/engineering/125-md-inflight-results.md).

**#127 (r127a, built, not flashed; lab `lab/lab127.patch` against "lab125 state (r125a)"):** the store's
microdescriptor card file synced and length-checked on every write (`tor-dirmgr` `lab_snapshot::MdFile`); a text
refused on read is recorded (`lab_snapshot::Refused`, `take_refused`, `drop_refused`), left out of the save in
place (`p4-tor` `dirflash::SKIPPED`, `Saved.left_out`) and dropped from the store (`lab_drop_refused`); the card
gate refuses instead of going ahead (`gate::WAIT_MAX` 120 s) and `try_acquire` no longer frees a permit it never
took; the card phase (`gate::Phase`, `phase`, `try_phase`) keeps a save and a refresh apart. Rows `res.cardphase`,
`res.mdfault`, `dir_saved.cardphase`, `dir_saved.mdfault`, `dir_saved.md_dropped`. Host tests: `md_fault_127`
(p4-tor; fails on r125a's code), `card_phase_127` (p4-tor), `refused_text_dropped_127` (tor-dirmgr `--lib`).
Results: [#127](../../docs/engineering/127-card-faults-results.md), draft PR [#41](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/41).
