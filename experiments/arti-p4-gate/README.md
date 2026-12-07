# Offline Guard checkpoint laboratory

This overlay starts with the verified #035 tree and the early-revision Waveshare profile. It uses the smaller SQLite library, a 1,572,864-byte memory arena and the timer-only offline runtime. The host exercises Guard selection. The target uses a synthetic single-member Guard sample and the same admission worker with the NVS backend.

## Prepare and test

Use the repository's Windows MSVC, locked Cargo cache, nightly-2026-10-19 and ESP-IDF 6.1.1 environment. Use the IDF environment's Python for the build and serial commands. Run these commands from the repository root, with a new short-path lab.

```powershell
$lab = 'D:/guard-lab'
$gate = (Resolve-Path experiments/arti-p4-gate).Path
$env:RUSTUP_TOOLCHAIN = 'nightly-2026-10-19'
$env:CARGO_NET_OFFLINE = 'true'
python -B "$gate/prepare.py" $lab
python -B experiments/arti-p4-state/test_host.py $lab
Push-Location $lab
cargo test --locked -p tor-guardmgr --features durable-restart-test --lib first_use_checkpoint -- --nocapture
Pop-Location
python -B "$gate/build.py" $lab
```

Preparation accepts `--source <local pinned Arti mirror>`. The guard overlay's manifest covers every prepared source and the Cargo.lock delta. The build outputs the explicit initializer in `matched/C` and the ordinary open-existing image in `matched/ordinary`.

## COM8 laboratory transition and replay

The initialization command below applies only to the authorized switch from the accepted #035 image. It verifies the old app and partition table, reads and verifies a private 256 KiB backup, erases exactly that partition and installs the initializer at the factory-app offset. Use fresh private output directories. Ordinary installations and replay have separate commands.

```powershell
python -B "$gate/board.py" initialize "$lab/matched/C" "$lab/init" --previous-app D:/st35ev/reader/arti_runtime_probe.bin
python -B "$gate/board.py" ordinary "$lab/matched/ordinary" "$lab/run"
python -B "$gate/board.py" initialize "$lab/matched/C" "$lab/init-replay" --replay "$lab/init/serial.raw"
python -B "$gate/board.py" ordinary "$lab/matched/ordinary" "$lab/run-replay" --replay "$lab/run/serial.raw"
python -B -m unittest discover -s "$gate" -p test_replay.py
```

The ordinary image reopens the existing fixture and advances its laboratory revision on each reset. It fails on incompatible state. The runtime has no erase path. The validator uses the common ROM, panic, identity, phase, heap and cleanup checks from #037, then checks each changed write, the observed timing intervals and the terminal request state. The retained per-trial timestamps use the board's microsecond timer. [Report #039](../../docs/engineering/039-guard-commit-results.md)

## Runtime integration boundary

This experiment measures asynchronous activation cancellation with one current request. The synchronous GuardMgr flush and final worker join still block their callers. Online integration must keep those paths off the sole Tokio worker, preserve independently valid receipts for concurrent circuits, and connect request revocation to actual channel I/O and the Guard-usability wait. See the integration boundaries in report #039 before enabling network providers.
