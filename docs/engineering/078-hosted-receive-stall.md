# Engineering Communication #078 — Fix the Hosted receive stall and get the Tor channel running

Repository: IT-and-MORE-Systems/arti-esp32p4
Branch: feat/local-channel-validation, reviewed head bf61e32
Talk to Sascha in German. Repository material in English.

GOAL
A Tor link channel on COM8 that authenticates, survives station loss and
authenticates again. Work until it runs or a real blocker is proven.

AUTHORIZATION (given by Sascha by sending this)
- Up to 20 local TCP connections on COM8 to the Windows peer. Retries are
  allowed. Keep one simple count, no per-case ledger.
- Update the Waveshare C6 to esp_hosted 3.1.0 over SDIO (part C).
- Not allowed: public relays, COM14, eFuses, Secure Boot, flash
  encryption, erase-flash, writes to the Guard partition.
- Restore #049 and verify Guard once at the end, not after every run.

HYPOTHESIS (verify in source first)
esp-hosted-mcu 235aca9 (v3.1.0):
1. eh_host_mcu_transport_init_event.c: s_slave_sdio_streaming_mode starts
   at 0. Without the EH_PRIV_TRANS_SDIO_MODE TLV, target_size becomes
   MAX_SDIO_BUFFER_SIZE = 1536.
2. eh_host_bus_sdio.c, sdio_rx_get_buffer(): once preallocated, a larger
   read returns NULL. The read task skips it and does not advance
   sdio_rx_byte_count, so the pending length stays too large for good.
3. The C6 reports no version, so it probably omits that TLV as well.
4. #077 D: the 1,440 and 37 byte segments need about 1,506 + 103 = 1,609
   bytes with headers if the C6 queues them together.
Open: why no board FIN or RST reached the capture. Check whether the
stuck read path also blocks TX.

A. HOST FIX (isolated overlay, never the shared ESP-IDF)
- If the SDIO mode TLV is missing while the host runs streaming mode,
  keep the staging buffers dynamic (target 0), with a sane upper bound.
- Backport upstream 200b5f5 (SDIO CRC recovery) and keep the #070 fix.
- Emit at boot: SDIO mode TLV seen, mode, TX queue size, staging target.
- Count and emit: skipped reads, largest read length, failed data reads.
- Host test: missing TLV plus a 1,609 byte read. The original code must
  stall, the fixed code must deliver both frames.
- Reuse the existing Rust archive if it matches. If Rust must be rebuilt,
  install the pinned nightly in a separate directory.

B. PROVE IT WITH THE OLD C6
1. Original Hosted logic plus the new counters only: one channel-loss run.
   Expected: TLV missing, skipped reads above 0, stall.
2. Fixed image: channel-loss, up to 3 runs.
If the counters contradict the hypothesis, say so and follow the data.

C. UPDATE THE C6 TO 3.1.0
Run this after B, whatever B shows, unless SDIO itself is unstable.
- Method and build notes: IT-and-MORE-Systems/SimpleGo, branch
  feat/phone-15c-lock-fixes, devices/esp32p4_jc4880/c6/README.md and
  platform/p4_c6_update.c. Read only, change nothing there.
- Use a small separate updater app with the C6 image embedded. No
  partition change. Check chip ID and appended SHA-256 before sending,
  chunks of EH_HOST_CP_OTA_CHUNK_MAX.
- The old C6 reports no version. Treat it as older than 2.6: no activate
  call, then restart.
- At most two update attempts. If OTA is refused, report the exact RPC
  and return code and continue with the fixed host on the old C6.
- Afterwards read the C6 version. Expected 3.1.0.

D. ACCEPTANCE
On the final combination, three channel-loss runs in a row: first leg
authenticated, station loss, reassociation, second leg authenticated,
zero remaining owners. Then one held and one linger run, rebuilt on the
same Hosted base. If D still fails with clean counters, use the rest of
the budget to locate the next boundary with the SG64 hooks.

E. REPORT #079, at most two pages
Cause proven or refuted, counters before and after, C6 version, result of
every run including failures, connections used, what still blocks a Tor
bootstrap. Correct #077 where needed: 536-byte retransmissions were lost
too and the board went silent, so packet size alone is not the cause.
If the bug is confirmed, draft an upstream issue for esp-hosted-mcu in
the report. Do not post it.

Archive this assignment as docs/engineering/078. Conventional commits by
module, privacy check as before. Pushing to feat/local-channel-validation
is authorized. Update PR #8, keep it unmerged, do not touch main.
Finish with a short German summary.
