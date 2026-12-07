# Offline client persistence session

The #045 overlay applies to the verified #039 tree at Arti revision `1feb307b60d84e6e87d5477728d2465b785e2f42`. The client owns the Guard manager, Pareto estimator and storage coordinator. The experiment exercises local Guard selection and cancellable channel receives on the timer-only offline runtime. [Current review results](../../docs/engineering/045-pr5-runtime-review-results.md) · [Original #043 measurements](../../docs/engineering/043-client-state-runtime-results.md)

## Build and host tests

Use the Windows lab environment, locked registry cache, nightly-2026-10-19 and ESP-IDF 6.1.1 Python with the Waveshare early-revision profile. Use fresh lab and output directories. A copy of a prepared #039 tree can also be advanced using `prepare.py LAB --from-prepared`. Preparation verifies the base before applying the overlay. The build produces a complete ordinary application with `STATE_PROVISION_IMAGE=OFF`.

```powershell
$session = (Resolve-Path experiments/arti-p4-session).Path
python -B "$session/prepare.py" D:/s45 --source D:/path/to/pinned/arti
python -B "$session/test_host.py" D:/s45
python -B "$session/build.py" D:/s45
```

The host driver runs the state, Guard, timeout, session and four review regressions. For the reviewed interleavings, use a separate verified copy, apply `evidence-045/reviewed-behavior.patch` there and run the command below in that copy with the host lab environment. All four cases must fail on their corresponding assertions. Each case seeds an isolated child process. The older synchronous-maintenance control remains available through `test_host.py DISPOSABLE_LAB --negative-copy`.

```powershell
$env:ARTI_STATE_TEST_DIR = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid()))).FullName
cargo test --locked -p p4-runtime-probe --features session-test --test review -- --nocapture --test-threads=1
```

## Ordinary board run and offline replay

Check the hardware handoff and COM8 reservation before writing. The driver checks the ordinary mode in the actual ELF, board revision, 32 MiB flash and partition table before writing the factory application. The board must already hold the migrated fixture. Each reset runs another workload and advances the fixture. The #043 recovery image and private pre-migration dump are recorded in the [hardware handoff](../../HARDWARE.md).

```powershell
python -B "$session/board.py" ordinary D:/s45/matched/ordinary D:/private/045-run
python -B "$session/replay.py" ordinary D:/s45/matched/ordinary D:/private/045-run/serial.raw D:/private/045-replay --experiment 045
python -B "$session/test_replay.py" D:/private/045-replay/records.jsonl
```

Replay is port-independent. Extract the matched archive into a fresh directory and repeat replay with its ordinary image to check the embedded ELF identity, raw UART, decoded records and verdict. Historical #043 replays use their original captures and image archive with `--experiment 043`. The original reproduction instructions are available at [the reviewed head](https://github.com/IT-and-MORE-Systems/arti-esp32p4/blob/ca56ae076056ba5b00cddd8909b4b7aa0790331e/experiments/arti-p4-session/README.md).
