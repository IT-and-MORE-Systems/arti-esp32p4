# Engineering Communication #055 — PR #7 review results

The exported diagnostic now returns its logical outcome while the socket worker can still own its descriptor. The board acknowledges physical retirement separately before reusing the diagnostic or releasing its station. Replay validates the positions and contents of resource measurements in the original UART records. The review baseline was `8b4eb82a8b6e6c7ac65be60301ffc5724ba38901` on accepted base `26315eb8d677ff3046bd6af1d624dc8d70c429cd`. The implementation commit is `103f93264cd6df955648619849e7e2ed38d4f37e`. [Assignment #054](054-pr7-review-follow-up.md) · [Historical report #053](053-network-channel-results.md) · [PR #7](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/7)

## Results matrix

| Check | Result | Observation |
| --- | --- | --- |
| F1, corrected outer caller | Host pass | Scheduled cancellation to caller 0.7732 ms. Actual cancellation call to caller 0.1221 ms. The caller received status 33 with one worker live. Both measurements meet the 500 ms budget. |
| F1, retirement and responsiveness | Host pass | The barrier held the native worker for 850.6736 ms after cancellation. A 55 ms retirement wait timed out and preserved the handle. Three heartbeat ticks elapsed during that wait. An unrelated socket in the same pool, driven by the caller’s runtime, connected, wrote, flushed and delivered its byte in 2.4596 ms. After release the caller acknowledged retirement in 4.1842 ms, saw zero workers, and admitted a fresh diagnostic. |
| F1, reviewed outer behavior | Expected assertion failure | Scheduled cancellation to caller 869.5026 ms. Actual cancellation call to caller 869.2157 ms. The reviewed function joined its worker before returning. The same 500 ms assertion failed with zero live workers at return. |
| F2, resource evidence | Offline pass | The strict parser consumed the expected ordinary snapshots, DMA records, per-task samples and terminal status in order for each of the 13 original captures. |
| Negative controls | 72 expected rejections | 27 ordinary and 35 reconnect resource mutations, three fatal-profile mutations and seven existing controls. The reviewed validator falsely accepted 16 checked mutations, including a renumbered omission, a negative heap measurement, a nonzero allocation counter, and a missing retirement value. |
| Original matched replays | Outcomes preserved | Five ordinary acceptance results, two explicit `reconnect-link-timeout` results, one `expected-fatal-stop`, and five observed early failures. Each UART file was paired with its archived application and ELF. |
| Neighboring host tests | 21 passed | Six network unit tests, one full loopback channel, four socket tests, four TLS tests and six Arti certificate tests. |
| Canonical underlay, channel and fault | Three builds passed | The pinned build driver, resolved Kconfig and component lock checks, final ELF routing audits and independent archive verification passed for all three profiles. |
| Remaining gaps | Open | Hardware execution of the corrected source, authenticated reconnect on COM8 and independent capture of whole-board traffic. The 12-attempt public campaign remains closed. This follow-up used host loopback fixtures, local archives and target builds. |

## F1 — caller completion and network ownership

`network_diagnostic` copies the input record and places an opaque retirement handle in the caller's initially empty slot. The diagnostic task sends one logical status through a single-use sender. Pre-admission errors and the cold-clock case use the same return path. On a successful operation, the clock and station generation are rechecked and the completion competes with cancellation on the operation token. A cancellation that wins prevents a subsequent success. The C loss path receives the status, captures the logical terminal instant and can wait for the station event while the worker is still retiring.

The diagnostic task keeps its runtime, provider and heartbeat until the native workers have closed their descriptors and released their slots. It records retirement duration and the final worker count, emits phase 5, and acknowledges cleanup. The retirement API consumes the handle on acknowledgement. Both the occupied handle and the diagnostic ownership flag prevent another diagnostic from creating a fresh socket pool during retirement. A timeout preserves ownership for another wait. The board reports a missed 12-second deadline and keeps Hosted and the netif live during further waits. A later acknowledgement permits cleanup and the expired attempt remains failed. A broken acknowledgement or outstanding disconnect RPC keeps the one-shot station quarantined. The existing overall 240-second laboratory deadline still aborts a hung run. The host regression exercised the timeout branch using a 55 ms wait.

The regression invokes the exported ABI, uses the real provider and blocks a native worker after socket creation. A controller holds the release sender. Dropping it unblocks the worker on an assertion failure or thread unwind. The historical control builds the reviewed function and retirement loop in a disposable workspace. Its fixture injection and unused handle argument let the same test call the old join path. A preliminary run shared a Cargo output directory with the historical control and produced a late return. That run was excluded. The reported comparison uses fresh, separate Cargo output directories. Three additional corrected runs also met both deadlines with one worker live at return. [Caller regression](../../experiments/arti-p4-network/files/p4-network/src/outer_test.rs) · [Reviewed control driver](../../experiments/arti-p4-network/test_previous_outer.py) · [Host results](../../experiments/arti-p4-network/review-055/host.txt)

## F2 — resource schema and historical evidence

Normal completions consume snapshots 1, 2, 5, 6. The two reconnect recordings consume 1, 2, 5, 5, 6. The fatal case ends after snapshots 1 and 2. The trace sampler's format string in the matched application selects the DMA and per-task schema independently of the supplied UART. Blocks 1 and 2 follow their matching snapshots. The shutdown block precedes snapshot 6. Phase 5 has only its ordinary snapshot.

The validator checks exact phase fields, sequence numbers, increasing timestamps, task/core/stack measurements, heap and DMA bounds, nonincreasing lifetime minima, and zero allocation failures in every tier. It checks the count and placement of the trace task records and rejects duplicate task IDs. Numeric fields require integer measurements. In particular, `retire_us` must carry a nonnegative integer. The five early attempts also replay their phase and retirement records against their own schemas.

Positive, identity, cold, underlay-cold and review-cold retained their recorded acceptance results. Pending-loss and channel-loss retained their replacement-link timeouts. The post-key-exchange entropy fault retained its fatal stop. First-primary, first-alternate, second-alternate, early-pending-loss and early-channel-loss retained failure codes 33, 33, 32, 57 and 33 respectively. These observations belong to the #052 images. Their call-to-return timings include the reviewed join. The original evidence directory and report #053 are byte-identical to the reviewed Git tree. [Replay results](../../experiments/arti-p4-network/review-055/replay.txt) · [Original artifact manifest](../../experiments/arti-p4-network/evidence/manifest.json)

## Build identity and reproduction

Independent preparation from the Git export and the target build tree produced the same 2,592-file SHA-256 digest, `8ce31f1fab3763e1ed89a7588137669eba6e0235acadde2fdc4b531d551efa6c`.

| Profile | Application bytes | Application SHA-256 | ELF SHA-256 |
| --- | ---: | --- | --- |
| underlay | 901,184 | `811623b40a17af83e406f920770dcc96e665fac8cd44eb7f9c2c63e8e6420a78` | `7b9a97e15af6dd2a31fbe6d5f41eb5961d4ed475f01a487e5d837e588804bbe4` |
| channel | 2,010,736 | `7205513893f128789243d7b5bb11eb60978e54ac74305a3fec24dcb6a0e0af11` | `6266bc5d5d350a4a56a2dd6dc04df953871755dd2f6f412cc24c93290b3ab525` |
| fault | 2,010,912 | `01004df41552f27f0e5c8ee946213f599f7401b3ed396f3d917b10796ccec1d3` | `2ca6b0d5c62a84e7b54f0dd6c1e4ea08268e8fb8a6847c36cf4a64a162ec6038` |

The new archive contains each configuration, factory application, ELF, linker map, section listing, disassembly routing audit, bootloader, partition table and flash argument record. Both dependency locks accompany the images. The Git-exported preparation inputs and SHA-256 inventory identify the overlay used to build them. [Build bundle](../../experiments/arti-p4-network/review-055/targets.zip) · [Preparation inputs](../../experiments/arti-p4-network/review-055/inputs.zip) · [SHA-256 inventory](../../experiments/arti-p4-network/review-055/manifest.json)

The Windows lab used IDF 6.1.1 at `051e4c4eb20346e043cdd47bc388fde75ff8af63`, Hosted 3.1.0 at `235aca95b52e3501b55eeb610b0275d288edc8c2`, Espressif GCC 15.2.0 and Rust nightly-2026-10-19. The following PowerShell commands reproduce the checks from the repository root with the verified #049 source, local pinned registry cache, Python with cryptography, and OpenSSL on PATH. The prepare destination must be fresh. The profile driver runs both the resolved configuration check and the final ELF routing audit. During development the underlay was built first and rebuilt from the final source after the channel and fault profiles. The archive uses that final underlay.

```powershell
$exp = (Resolve-Path experiments/arti-p4-network).Path
. D:/sq31-evidence/env.ps1
$env:PYTHONUTF8 = '1'
python -B "$exp/prepare.py" D:/p48 D:/n54
python -B "$exp/source_digest.py" D:/n54
$env:CARGO_TARGET_DIR = 'D:/n54host-ok'
python -B "$exp/test_host.py" D:/n54
Push-Location D:/n54
cargo test --locked -p tor-proto --lib channel::handshake::test::certs
Pop-Location
python -B "$exp/test_previous_outer.py" D:/p48 D:/
python -B "$exp/verify_evidence.py"
$env:IDF_TOOLS_PATH = 'D:/SimpleGo/espressif'
$env:IDF_PYTHON_ENV_PATH = 'D:/SimpleGo/espressif/python_env/idf6.1_py3.13_env'
. D:/SimpleGo/esp-idf/v6.1.1/export.ps1
$env:CARGO_TARGET_DIR = 'D:/gg39/target'
$env:CC_ENABLE_DEBUG_OUTPUT = '0'
foreach ($profile in 'underlay', 'channel', 'fault') {
    & "$exp/build.ps1" D:/n54 $profile
    if ($LASTEXITCODE) { throw "$profile failed" }
}
python -B "$exp/review-055/verify.py"
```

The board-level 500 ms result, response to an actual lwIP retirement stall and replacement-channel authentication still require hardware evidence. The host latency measurements and the original UART files have separate artifact identities.
