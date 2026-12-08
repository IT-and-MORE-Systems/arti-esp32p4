# Engineering Communication #080 — First live Tor bootstrap on the ESP32-P4

Repository: IT-and-MORE-Systems/arti-esp32p4
Start in: C:\Projects\SimpleGo\arti-esp32p4
Create worktree: C:\Projects\SimpleGo\arti-esp32p4-bootstrap
New branch: feat/tor-bootstrap from 71612f1 (feat/local-channel-validation)
Read first: docs/engineering/079, 053, 049, 045 and docs/ROADMAP.md.
Talk to Sascha in German. Repository material in English.

GOAL
On COM8: Arti bootstraps from the public Tor network, builds a circuit,
opens one stream through an exit and one to a v3 onion service. Work
until it runs or a real blocker is proven with numbers.

AUTHORIZATION (given by Sascha by sending this)
- Public Tor network access from the Windows PC and from COM8.
- At most 10 bootstrap attempts on the PC and 20 on the board. Keep
  Arti's own retry and backoff logic. No tight loops against relays.
- App flashing on COM8 as needed.
- Not allowed: COM14, eFuses, Secure Boot, flash encryption, erase-flash,
  C6 firmware changes, partition changes, writes to the Guard partition.
- Restore #049 and verify all Guard bytes once at the end.

SECURITY RULES
- Never weaken consensus signature checks, time checks, relay identity
  checks or path selection. Never use a reduced relay list to save RAM.
- No direct connection or local DNS lookup for application streams.
- Guard state stays in RAM in this step. Mark the image as lab only.

KNOWN LIMITS IN OUR OWN CODE (verify, then lift them)
- SQLite directory cache: max_page_count 256 x 4 KiB = 1 MiB, inside a
  fixed arena of 1,572,864 bytes.
- The client runs on OfflineRuntime, which refuses every socket.
  GuardMgr::new_offline and manual bootstrap are offline paths too.
- p4-network stream provider: 6 slots, 4 KiB buffers. Its diagnostic
  wrapper ends every operation after 30 s.
- lwIP: TCP window 5,760 bytes, receive mailbox 6.
- State limits: 16 KiB per object, 64 KiB in total.

A. MEASURE ON THE PC FIRST
1. Run the pinned Arti with our features and a counting allocator through
   one real bootstrap.
2. Report: consensus and microdescriptor size, download size, cache size,
   peak heap and settled heap, the largest single allocations. Estimate
   the 32-bit figures, or measure them on a 32-bit build if that is cheap.
3. Compare with about 29 MB free PSRAM and choose the cache design:
   larger SQLite arena, a compact RAM store behind the dirmgr Store trait,
   or another option. Avoid holding the same data twice.
4. If the peak does not fit, reduce it without touching the security
   rules: streaming parse, smaller batches, freeing raw text early.
Continue with B unless the numbers prove it cannot fit.

B. BUILD THE LIVE CLIENT
- Real runtime: existing socket provider, rustls with ring, platform
  clock and entropy from #049, Hosted fix overlay from #078.
- UTC comes from the PC over UART, as before.
- Directory data and large buffers go to PSRAM. Keep internal RAM for
  DMA, lwIP and stacks.
- Raise the TCP window as far as memory allows and measure the effect.
- Emit progress: bootstrap percent, phase, bytes, internal heap and PSRAM
  (free, minimum, largest block), task stack reserves.
- Test on the host first with the same client code.

C. RUN ON COM8, IN THIS ORDER
1. Bootstrap to 100 percent.
2. Build a three-hop circuit.
3. Exit stream: request to check.torproject.org through Tor. Use HTTPS
   if it is cheap to link, otherwise port 80.
4. Onion stream: HTTP request to the Tor Project's own v3 onion site.
   Take the address from an official Tor Project source.
5. Three complete cold starts in a row with steps 1 to 4.
6. One 30-minute run with a stream every minute and one WLAN loss.
If a step fails: what demonstrably works, what is the exact difference,
which state changed. Fix forward and continue.

D. REPORT #081, at most two pages
- Result per step, including failures, and attempts used.
- Time to 100 percent and time per phase.
- Peak and settled PSRAM and internal RAM, stack reserves, image size.
- What the Phone would need: flash, PSRAM and internal RAM for Tor.
- What is missing before Guard state may be persisted.
- No leak claim without a capture that supports it.

Publish no relay addresses of our guards, no IPs, MACs, SSIDs or
credentials. Run the privacy check before every push.
Archive this assignment as docs/engineering/080. Conventional commits by
module. Pushing to feat/tor-bootstrap is authorized. Open a draft PR
against feat/local-channel-validation. Do not merge, do not touch main.
Send Sascha a short German note after A, then continue without waiting.
Finish with a short German summary.

## Addendum 2 — Arti bug, flash space, stacks

Finish the current run first. Do not restart work because of this note.

1. The internal Arti error behind the abort in run 2: name its source
   location, message and cause in #081. Disabling backtraces is fine, but
   the error itself must be explained and fixed or shown to be harmless.

2. Sascha allows one partition change on COM8 (replaces the earlier ban):
   factory may grow from 4 MiB to 8 MiB, 0x10000 to 0x80ffff. tor_state
   stays at 0x810000 with 256 KiB and is not written. Do not move nvs or
   phy_init. No erase-flash. Check the Guard bytes before and after, and
   adapt the layout check in the board tools.
   Use it only if you need the space: image too large, missing logs for
   debugging, or opt-level s proves too slow. If you use it, restore zstd
   and xz. At the end, restore the original table together with #049.

3. Stacks in PSRAM: measure the real high-water mark per task and reduce
   256 KiB to what is needed plus reserve. Note in #081 that key material
   can then sit on external RAM, and which tasks must keep internal
   stacks, above all the later Guard writer.

4. Add to #081: what Tor alone costs in flash, separated from Wi-Fi,
   ESP-IDF and lab code, and whether the missing zstd and xz support
   changes the directory requests compared with a standard Arti client.

5. The PC figures come from nightly-2026-10-23 and partly from an
   unpinned Cargo.lock. Mark them as such. A repeat is only needed if the
   board figures differ clearly.

Push the current state to feat/tor-bootstrap after the privacy check, so
that it can be reviewed. Then continue.
