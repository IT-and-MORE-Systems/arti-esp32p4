# SimpleGo Engineering Communication #045

**7 December 2026 · Native Tor Engineering · PR #5 follow-up review**

Both review findings are fixed. All four regressions fail with the reviewed behavior and pass with the correction. The updated ordinary COM8 image completed twelve changed writes with six live local operations. All twelve waiter completions preceded their respective NVS set exits, and the maximum planned-due-to-waiter interval was **18.919 ms** against the 500 ms limit. The final observed Guard fixture revision was **42**. [Assignment #044](044-pr5-runtime-review-assignment.md) · [Original report #043](043-client-state-runtime-results.md)

## R1 · Due maintenance now runs at the next dispatch

The reviewed actor polled the bounded trigger queue first. With one write held in the physical backend, two queued same-key triggers and the opposite component dirty, both Guard-only and timeout-only traffic won the next dispatch even after the timer expired. The opposite key still had its old durable value when the successor trigger was selected.

The actor now polls the fused timer first. Once the in-progress command and its accepted physical dependencies can finish, the next dispatch runs the periodic Guard capture and then the timeout capture. Zero additional ordinary trigger dispatches intervene. The next 60-second interval starts after both periodic operations return. Storage delay can extend the elapsed time. The existing channel and retirement path terminate maintenance on close.

Both regression directions run the client actor, capture code, coordinator and verified-write backend. The test makes the first timer ready while a real commit is held, keeps the bounded queue supplied and pauses the next ordinary trigger before capture. An independent manager reads the opposite key from the verified committed envelope at that point. All accepted trigger replies resolve and explicit drain completes. Only the host feature supplies the injected deadline and dispatch pause. The autonomous 60-second test also runs.

## R2 · Monitor FIFO defines the final Guard snapshot

At the reviewed head, the physical writer could serialize the Guard sets and publish `Closed` while a successful `Selection::connect` still had an outcome queued in the paused Guard status daemon. Reopening yielded an unconfirmed Guard. The earlier sampled-Guard checkpoint did survive.

Close first retires the coordinator, revokes operation generations and stops new admissions. After processing accepted jobs, the physical writer sends a final-snapshot request into the same FIFO as upstream monitor reports. **Enqueuing that request is the cutoff.** The daemon applies every preceding outcome, serializes the Guard sets under the component lock, sends the bounded bytes back and exits. Reports that race with close follow FIFO insertion order. A success published after the marker has no effect on the retired manager. The ordinary monitor still publishes its single outcome. A caller can retain either a Selection or Usability through drain.

The Guard mutex is released before waiting. The storage thread waits for the independent asynchronous daemon, which completes the snapshot without storage I/O or a writer permit. The sole Tokio worker remains available. The final closure retains the components and runtime while the writer persists Guards and timeouts. The cleanup thread joins the writer, handles uncertainty and releases its namespace ownership before publishing `Closed`. Dropping the drain receiver leaves that sequence running.

The host regression pauses only the real FIFO consumer. In the early case a real connection queues its success, the application drops the drain receiver and keeps its usability object. In the boundary case the local attempt has completed and the success publication is held until the marker is queued. Both exercise prompt revocation and keep an unattempted selection alive through join. On reopening, the early case has one applied success, a confirmed identity and a confirmation timestamp. The late case has zero applied successes and an unconfirmed Guard. Neither case reaches `Closed` while the consumer is paused.

[Regression source](../../experiments/arti-p4-session/files/p4-runtime-probe/tests/review.rs) · [Reviewed-behavior substitution](../../experiments/arti-p4-session/evidence-045/reviewed-behavior.patch)

## Scope and accounting

The eight independently revocable operation slots, checked generations, bounded jobs, per-key ordering, latest-envelope staging, managed-key exclusion and global revocation on uncertainty retain their #043 implementation. Four runtime capture permits each cover at most 16 KiB of serialized payload. Final capture can allocate an additional bounded 16 KiB object outside those permits. Envelope staging, readback and temporary parsed metadata are additional allocations. The standalone experiment measures the offline client and local operations. The 40 KiB additional-internal-RAM target requires measurement in the integrated messenger. Tor circuit construction, socket shutdown and SMP isolation remain outside the measured workload. The hosted CircMgr retains its hosted storage path, and the offline session supplies the client-managed components. Real network providers remain disabled.

## Host and replay checks

The full host run passed 21 top-level tests, counting child-process fixtures once under their parent. These comprise 11 state tests, Guard restart, device policy, constructor workload, first-use checkpoint, estimator load, the existing session lifetime test and four new regressions. The existing session test took 60.23 seconds. A separate disposable copy reproduced all four review failures with the two reviewed behaviors restored. The synchronous-maintenance substitution also failed the 500 ms heartbeat assertion as expected. The first attempt to link this optional control overlapped a running Windows test executable in the shared cache. Running the control after the suite completed produced the expected assertion and restored the source. [Validation logs](../../experiments/arti-p4-session/evidence-045/045-validation-logs.zip)

The measured run yielded 35 UART records. The actual ELF embedded in the factory application matched the boot record. A second replay using freshly extracted archived artifacts reproduced both JSONL and verdict byte-for-byte. Seven evidence mutations were rejected. Both historical #043 captures also replayed offline to their original records and verdicts, including the seven original ordinary mutation controls. [Raw UART](../../experiments/arti-p4-session/evidence-045/ordinary.raw) · [Decoded records](../../experiments/arti-p4-session/evidence-045/ordinary.jsonl) · [Replay verdict](../../experiments/arti-p4-session/evidence-045/ordinary-verdict.json) · [Mutation controls](../../experiments/arti-p4-session/evidence-045/replay-controls.txt)

## Ordinary COM8 measurements

Every trial wrote 64,690 bytes through NVS with an external set buffer. All twelve cancellation calls, waiter completions and post-cancel deliveries to the five siblings occurred inside their corresponding set intervals. Across the boot the siblings completed 175 measured deliveries before and after the cancellations combined. Replacement generations 7 through 18 restored six active operations each time. The maximum cancellation call lasted 3 µs, the maximum call-to-waiter interval was 14 µs and the longest status query took 8 µs.

| Trial | Key | NVS set, µs | Request late, µs | Call to waiter, µs | Due to waiter, µs | Heartbeat gap, µs | Siblings before / after | Call inside set |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1 | Guards | 838,887 | 18,866 | 10 | 18,876 | 45,047 | 10 / 5 | Yes |
| 2 | Timeouts | 858,224 | 14,774 | 13 | 14,787 | 40,183 | 10 / 5 | Yes |
| 3 | Guards | 866,272 | 16,869 | 11 | 16,880 | 43,040 | 10 / 5 | Yes |
| 4 | Timeouts | 843,456 | 10,610 | 14 | 10,624 | 36,005 | 10 / 5 | Yes |
| 5 | Guards | 853,711 | 17,422 | 12 | 17,434 | 43,618 | 10 / 5 | Yes |
| 6 | Timeouts | 851,525 | 11,673 | 13 | 11,686 | 37,057 | 10 / 5 | Yes |
| 7 | Guards | 843,300 | 9 | 11 | 20 | 46,216 | 5 / 5 | Yes |
| 8 | Timeouts | 866,799 | 17,128 | 13 | 17,141 | 42,521 | 10 / 5 | Yes |
| 9 | Guards | 839,757 | 16,931 | 11 | 16,942 | 43,090 | 10 / 5 | Yes |
| 10 | Timeouts | 834,493 | 17,990 | 13 | 18,003 | 43,397 | 10 / 5 | Yes |
| 11 | Guards | 838,918 | 18,909 | 10 | 18,919 | 45,077 | 10 / 5 | Yes |
| 12 | Timeouts | 839,544 | 15,846 | 13 | 15,859 | 41,266 | 10 / 5 | Yes |

Final drain took 31,567 µs. The peak counters recorded six slots, one outstanding job and 512 bytes of serialized capacity under the runtime permits. The 16 KiB physical writer on core 0 at priority 3 retained at least 14,328 stack bytes in trial samples. The 24 KiB executor worker on core 1 retained at least 19,808. The 8 KiB cleanup thread on core 1 at priority 5 retained 7,340 after join. Main retained 6,436. The lowest observed free internal and PSRAM values in writer samples were 335,432 and 29,111,036 bytes. Whole-boot minima were 331,364 and 29,108,792. Task counts were 6 at entry, 9 with the session, 7 after drain and 6 after runtime cleanup. The probe recorded both provider denials, zero allocator failures and zero SQLite exhaustion events.

| Ordinary measurement | #039 | #043 | #045 | #045 minus #043 | #045 minus #039 |
|---|---:|---:|---:|---:|---:|
| Application bytes | 2,478,800 | 2,753,344 | 2,757,504 | +4,160 | +278,704 |
| Phase 31 free internal bytes | 376,048 | 338,408 | 338,380 | −28 | −37,668 |
| Phase 31 free PSRAM bytes | 29,525,772 | 29,247,240 | 29,243,144 | −4,096 | −282,628 |
| Phase 31 tasks | 8 | 9 | 9 | 0 | +1 |

## Installed state and provenance

The hardware handoff and current project activity showed no superseding COM8 reservation. Before writing, esptool matched the previous board identity, ESP32-P4 v1.3, 32 MiB flash, the partition table and the installed #043 application against its recovery image. The verified private pre-migration partition dump remains at the location recorded in the handoff. The ordinary-only build used the same sdkconfig bytes as #043. The driver verified the linked ordinary mode and wrote only the factory app at 0x10000. The partition at 0x810000 retained its existing format and contents through installation. The six measured Guard writes advanced revisions 37 through 42. The bootloader in the archive is a build output. The installed bootloader was retained. [Hardware handoff](../../HARDWARE.md)

The reviewed #043 source is pinned at `ca56ae076056ba5b00cddd8909b4b7aa0790331e`, based on the accepted PR #4 merge `2b8042ccaa097bfc343b566c94b8bb7b2dc144ca`. The #043 report, UART files, archives and verdicts retain their original identities. The corrected overlay was independently applied to the verified #039 tree. The toolchain used Arti `1feb307b60d84e6e87d5477728d2465b785e2f42`, Rust `nightly-2026-10-19` and ESP-IDF 6.1.1 at `051e4c4eb20346e043cdd47bc388fde75ff8af63`. The release target used only the probe's `constructor` feature with default features disabled. The host enables `session-test` and its observation hooks.

| #045 input or artifact | SHA-256 |
|---|---|
| Prepared source, 2,147 files | `ccdb391635f732b24d5ec726cc96d93cb47f5de525ae52306adbb2de34067df7` |
| Overlay manifest | `aa6883c3ce60d55c6bd49c2e6322df0af572b4ab4b7efb3b3c0615930cac3aa4` |
| Final Rust static archive | `32b73fabcacdc62928aa8d668f30200c5bede47dd0ef7c69a9f1c75895b2caee` |
| Installed ordinary application | `ec5e2d40048357d567c6e5887bbbe83cf2ab3e785042bd4797e89260498b2140` |
| Matched ordinary ELF | `fa92ca1c7b04e8190c163a45e966e04660a98ce5388b885966b054ab378fa96d` |
| UART | `f755e2b9048d825e80b6cc62030f37ca2c999bae499b0a873a6562b660733262` |
| Matched target archive | `3979faaef0161fe94a41690b9f73e6d48f363c286ab0f23749b2ef8335b4314f` |

[Input and tool hashes](../../experiments/arti-p4-session/evidence-045/inputs.json) · [Matched artifact hashes](../../experiments/arti-p4-session/evidence-045/images.json) · [Target archive](../../experiments/arti-p4-session/evidence-045/045-target-artifacts.zip) · [Reproduction](../../experiments/arti-p4-session/README.md)
