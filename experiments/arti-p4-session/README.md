# Offline client persistence session

The #043 overlay applies to the verified #039 tree at Arti revision `1feb307b60d84e6e87d5477728d2465b785e2f42`. The client owns the Guard manager, Pareto estimator and storage coordinator. The experiment exercises local Guard selection and cancellable channel receives on the timer-only offline runtime. [Measurements and integration boundaries](../../docs/engineering/043-client-state-runtime-results.md)

## Reproduction

Use the accepted Windows Rust and ESP-IDF environment, the locked registry cache and a short local lab path. Build with the IDF 6.1.1 Python, the pinned nightly and the Waveshare early-revision configuration. A separate disposable checkout is required for the scheduling negative control.

```powershell
$session = (Resolve-Path experiments/arti-p4-session).Path
python -B "$session/prepare.py" D:/s43 --source D:/path/to/pinned/arti
python -B "$session/test_host.py" D:/s43
python -B "$session/build.py" D:/s43
```

A copy of an already prepared #039 tree can be advanced with `prepare.py LAB --from-prepared`. The tool verifies its complete input digest before patching. Run `test_host.py DISPOSABLE_LAB --negative-copy` on a separate verified #043 tree to substitute a synchronous wait, check that the heartbeat assertion fails, and restore the original source.

## Board transition and offline replay

The migration is for the verified #039 fixture. The board driver pins COM8, identifies v1.3 and 32 MiB flash, verifies the partition table, and checks the linked mode against the ELF. Preserve the private dump outside the repository. The migration application opens the existing namespace, checks the previous synthetic identity and empty address list, writes a smaller padding value and supplies a documentation address. Ordinary boot opens existing state. Each run uses a fixed laboratory wall clock of 2026-01-02 UTC and real monotonic deadlines.

```powershell
python -B "$session/board.py" preserve D:/path/to/039/ordinary D:/private/043-preserve
python -B "$session/board.py" migrate D:/s43/matched/migrate D:/private/043-migrate --backup D:/private/043-preserve
python -B "$session/board.py" ordinary D:/s43/matched/ordinary D:/private/043-run
python -B "$session/replay.py" migrate D:/s43/matched/migrate D:/private/043-migrate/serial.raw D:/private/043-migrate-replay
python -B "$session/replay.py" ordinary D:/s43/matched/ordinary D:/private/043-run/serial.raw D:/private/043-run-replay
python -B "$session/test_replay.py" D:/private/043-run-replay/records.jsonl
```

Replay is port-independent. Supply the matched image directory containing the application, ELF, bootloader, partition table and flasher arguments. Each replay writes decoded records and a JSON verdict into a new output directory.
