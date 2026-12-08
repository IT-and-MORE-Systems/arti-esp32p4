# Engineering Communication #073 — Matched MIN_MODEM versus NONE comparison

**Both power-save profiles failed the one-byte echo identically.** The images were the corrected review-070 images, and both mode changes were read back. With the C6 station in MIN_MODEM the probe returned rc 72, and with power saving disabled it returned rc 72 too. In both runs the host captured the peer's reply twice, the board never acknowledged it, and no one-byte inbound segment reached the first tuple-matched Hosted/SDIO hook. Worker retirement resolved, the original MIN_MODEM mode was set back and read back, and ordinary #049 recovery passed after each case. **This comparison does not support attributing the missing reply to Wi-Fi power saving.** Both authorized admissions were used, one per profile. [Assignment #072](072-matched-power-save-trial.md) · [Hosted RPC lifetime, #071](071-hosted-rpc-lifetime-results.md) · [Previous receive comparison, #067](067-two-case-receive-results.md)

| Dimension | `ps-min` (MIN_MODEM) | `ps-none` (NONE) |
| --- | --- | --- |
| Image identity | VERIFIED. One boot record of ELF `820884e0…`, before every policy event | VERIFIED. One boot record of ELF `64a1870e…`, before every policy event |
| Mode setup / probe attempted | VERIFIED. Original 1, setter 0, readback 1 / attempted | VERIFIED. Original 1, setter 0, readback 0 / attempted |
| Pre-close exchange (`rx68_exchange_rc`) | FAIL, 72 | FAIL, 72 |
| Worker completion / retirement | `rx68_probe_rc` 72, retired 1 / RESOLVED | `rx68_probe_rc` 72, retired 1 / RESOLVED |
| C6 mode restoration | VERIFIED. Restore setter 0, readback rc 0, mode 1 | VERIFIED. Restore setter 0, readback rc 0, mode 1 |
| Device terminal | FAIL, rc 72, equal to controller result | FAIL, rc 72, equal to controller result |
| Atomic reservations / observed openings / validated peer accepts | 1 / 1 / 1 | 1 / 1 / 1 |
| Recording / association / coverage / endpoint policy | PASS / PASS / PASS / PASS | PASS / PASS / PASS / PASS |
| SG64 observation | GAP, 44 records, 0 lost, 17 missing requirements | GAP, 31 records, 0 lost, 17 missing requirements |
| Ordinary recovery | PASS. #049 ELF, zero protected storage calls | PASS. #049 ELF, zero protected storage calls |

The `ps-min` analysis met every progression condition: worker retirement resolved, C6 mode restoration verified, terminal result matching and ordinary recovery PASS. The single progression decision was recorded in the #072 ledger before `ps-none` was reserved. Neither case was retried.

## Matched receive evidence

Host packet times are milliseconds from the first SYN of each connection. They are taken from the unfiltered pre-ICS capture, and every row is attributed by role only. The Windows peer submitted its echo in 34 µs for `ps-min` and 68 µs for `ps-none`, measured around the host send call.

| Host packet event | `ps-min` (ms) | `ps-none` (ms) |
| --- | ---: | ---: |
| First SYN-ACK | 0.104 | 0.104 |
| Repeated board SYN / repeated SYN-ACK | 861.818 / 1,003.107 | 548.287 / 1,001.646 |
| Board handshake ACK / first `P` request | 1,008.101 / 1,009.094 | 1,006.256 / 1,006.685 |
| Peer `P` reply, ACK 2 | 1,009.161 | 1,007.608 |
| Board `P` retransmission / peer pure ACK | 2,358.059 / 2,358.093 | 2,047.555 / 2,047.615 |
| Peer `P` retransmission | 4,071.959 | 4,071.164 |
| Board FIN, still ACK 1 / peer FIN | 5,013.188 / 5,013.316 | 5,013.644 / 5,013.822 |
| Final board RST/ACK, still ACK 1 | 5,127.012 | 5,099.772 |

The pattern matches #067. The board sent its single `P` and closed after the four-second combined exchange bound. It never acknowledged the reply in either mode. Each case had one board opening, and the peer accepted and validated one connection. In both cases the peer received `P`, submitted `P` and observed EOF.

**SG64.** Both runs recorded the same early receive stages. Inbound frames of the matched flow reached the SDIO hook, the netif, pbuf, TCP/IP input, the TCP header and checksum checks and the active PCB. Only frames without payload were recorded:

- In both runs, the repeated SYN-ACK arrived while the PCB was in SYN_SENT.
- In both runs, the peer's pure ACK arrived in ESTABLISHED.
- In `ps-min`, one further peer segment, the ACK or the FIN after the board's FIN, arrived in FIN_WAIT_1.

Neither run recorded the reply's one-byte segment at the first tuple-matched SDIO hook, so the 17 byte-specific requirements remain missing in both. The native receive summary recorded 400 (`ps-min`) and 401 (`ps-none`) would-block reads with a maximum gap of 14.854 ms, and no positive read. No allocation failure, checksum rejection or window rejection was attributed. [Per-case SG64 rows, controller values and packet timelines](../../experiments/arti-p4-network/review-072/observations.json)

## Images, configuration and identities

Both cases used the corrected review-070 images published by #071. Before any serial access, the runner checked several things:

- The local archive hash, `0c405e53…`.
- Each application and ELF digest against the manifest, including the ELF digest embedded in each application.
- The generator revision, `d8ea5c1`.
- The requested modes, 1 and 0.
- The factory layout.

No firmware change was needed, so no image was rebuilt. Both profiles link the unchanged Rust archive `d8493cd6…` reused from #069, as recorded in #071. The shared Rust toolchain was not repaired.

| Profile | Requested mode | Application SHA-256 | ELF SHA-256 |
| --- | --- | --- | --- |
| `ps-min` | 1 (MIN_MODEM) | `d1b795663461bcf28e65f8fb0508d4c5cb78add1a02d64724795dae839196806` | `820884e0c5354e22c481e90035bce82d134cf3d3a1081b8e39a5e74d47790730` |
| `ps-none` | 0 (NONE) | `6dec2a1ffcc1141cdd7c5712f24175c4d5e8a53cae18964c9eeaae6fe210a1a7` | `64a1870e008e2944bf042996dc530a877c75bd9531102724be75e0f699cc0dd3` |

Both runs used host checkpoint `5ab10fbd6a65a76f68f850f1a17a58378b181939`. The runner refused uncommitted runner sources. The separate #072 ledger contains exactly two reservations, in the order `ps-min` then `ps-none`, plus one progression decision. It has no refund or retry operation. Its SHA-256 is `4c9eaba6…`. The #058, #062 and #066 ledgers retain their published hashes. [Manifest with executed host sources, evidence digests and ledger hashes](../../experiments/arti-p4-network/review-072/manifest.json) · [Runner](../../experiments/arti-p4-network/rxdiag/ps_campaign.py) · [Publication reducer](../../experiments/arti-p4-network/rxdiag/ps_publish.py)

## Preflight, installation, restoration and recovery

Preflight checks on COM8 confirmed:

- the expected ESP32-P4 revision v1.3, whose base MAC matched the identity record;
- 32 MB flash and the accepted partition table;
- the installed ordinary #049 application;
- all 262,144 Guard bytes, equal to the reference.

The Guard partition was privately backed up and checked. The #049 recovery application `211880ef…` and its ELF `1de91230…` were verified before use.

For each case, only the factory application slot was written. The bootloader, partition table and all other flash stayed unchanged. After each write, readback verified the application and all Guard bytes. After each case, the #049 application was restored. Readback verified it, the table and all 262,144 Guard bytes. The recovery boot reported the #049 ELF, PASS and zero protected storage calls. COM14, the C6 firmware, eFuses, Secure Boot and flash encryption were not touched.

Each case reported the restore setter and its readback separately. Both reported setter 0, readback rc 0 and mode 1, which equals the original mode. A successful P4 recovery boot is not used as evidence of C6 restoration. That rests only on the readback.

The session-only hotspot used temporary credentials stored only in the private root. Before reset, the pre-ICS recorder, the station witness and the out-of-band peer readiness were armed. The reservation was taken atomically, immediately before the RAM-only provisioning frame. After both cases, Windows verified that the hotspot was Off and the prior settings were back. The temporary credential file and session marker were removed, and the existing WLAN credential file kept its hash. Raw captures, full UART logs, private manifests, peer records and backups remain private.

## Review follow-ups

**Board choice (1A).** The cause of the #071 configuration change is now established. With the pinned IDF 6.1.1 tools, a fresh lab's first reconfiguration resolves `ESP_HOSTED_P4_DEV_BOARD_FUNC_BOARD` and writes the accepted #055 sdkconfig byte for byte. A later reconfiguration reads that file back and resolves `P4_DEV_BOARD_NONE`, because the choice still carries `# default:` markers. The #069 lab was configured once. The #070 lab was reconfigured.

`build.ps1` now runs a small preparation step for the power-save profiles. Before reconfiguration, `board_choice.py seed` writes the accepted configuration with only the marker above `FUNC_BOARD` removed. kconfgen then keeps the board as a user value. After reconfiguration, `board_choice.py check` accepts two forms of the profile sdkconfig: the accepted file, or that file without exactly the five markers of this choice. It also requires the generated `sdkconfig.h` to equal the accepted header (`470c5b8d…`) and to define `FUNC_BOARD`. The packager no longer drops every `# default:` line. It accepts only those five lines. [Board-choice step](../../experiments/arti-p4-network/rxdiag/board_choice.py) · [Controls](../../experiments/arti-p4-network/rxdiag/test_board_choice.py)

Real `idf.py reconfigure` controls in fresh build directories gave these results:

| Control | First reconfiguration | Second reconfiguration |
| --- | --- | --- |
| Seeded | `FUNC_BOARD`, accepted header, check PASS | `FUNC_BOARD`, accepted header |
| Unseeded fresh lab | Accepted file byte for byte, accepted header | `NONE`, different header, check refused |
| Changed value (`FREERTOS_HZ=1000`) | Check refused for sdkconfig and header | — |

The existing `verify_config.py` passed all three, so the new check is what catches the difference. Unit controls also refuse several configurations: a configuration that selects `NONE`, a changed SDIO clock, an unrelated removed marker, a partial set of board markers, the seed form itself, and an unpinned header. Repackaging the #070 lab with the narrowed packager reproduced the review-070 archive hash exactly. The #069 and #071 artifacts are unchanged.

**Slot coverage (1B).** The `slot_reuse` scenario and the regression loop run 17 sequential synchronous calls. Each call retires its slot before the next one registers, so the freed slot is reused. They never occupy all 16 slots at once, and table exhaustion is not covered. The #071 report, `contrast.c`, `lifetime.c` and `test_rpc.py` now say so. The host suite was rerun, and its contrast record is byte-identical to `review-070/rpc-contrast.json`.

## Runner and telemetry binding

The #072 runner stores UART through its allowlist filter. That filter rewrites the diagnostic boot record to `{"boot_elf": …}` and the terminal record to `{"event": "result", …}`. The #071 interpreter accepted only the raw boot form and did not bind the terminal result. Now it accepts both boot forms. It also requires exactly one device result, after the last policy event and equal to the expected controller result. A deadline record, a duplicate, a contradictory status or a different rc stays an explicit issue.

Before opening COM8, the runner passes synthetic device output for the selected profile through its own filter and interprets the stored transcript. It refuses to proceed unless three conditions hold:

- the transcript binds the profile, the ELF and the terminal result;
- the other profile and the other ELF are rejected;
- a contradictory terminal result is rejected.

Six suites passed before hardware use:

- seven runner controls, covering ledger order, single use, the irreversible gate, closed-ledger refusal, the archive profiles with a substituted image, stored transcripts and opening counts;
- seven telemetry groups;
- 30 controller scenarios;
- four board-choice groups;
- four #066 runner controls;
- five echo/observer groups on Linux.

[Runner controls](../../experiments/arti-p4-network/rxdiag/test_ps_campaign.py) · [Telemetry controls](../../experiments/arti-p4-network/rxdiag/test_ps_telemetry.py)

## Conclusion and limits

Within this matched pair, disabling Wi-Fi power saving did not change the result. Both runs used the same images apart from the requested mode, the same numeric endpoint, the same one-shot peer and the same bounds. The board sent its request and received the handshake segments and pure ACKs. It never received the one-byte reply at the first SDIO hook, although the host transmitted that reply twice. The missing reply therefore remains in the interval between host-side transmission and validated P4 station-frame observation, as in #067. Power-save mode is not supported as its cause.

Limits:

- This is one run per mode, not a rate or a statistical comparison.
- The capture observes the hotspot's pre-ICS side, not the air interface. It cannot show whether the C6 received the frame over the air.
- The C6 version RPC again returned −1 in both runs, so the installed C6 firmware version remains unknown.
- The C6's own handling of the frame is not instrumented.
- Both runs began in MIN_MODEM, so neither tested a C6 that had stayed in NONE since boot.
- The exact failing component inside the interval remains unresolved.

#072 spent exactly two admissions. The public-relay campaign remains closed. B remains FAIL at preparation, C remains NOT_STIMULATED, D remains FAIL and the historical E verdicts keep their original scope.
