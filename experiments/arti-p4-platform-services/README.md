# Offline platform services on Waveshare P4

This opt-in experiment layers onto the accepted #045 preparation. Its standalone application registers the P4 entropy provider before entering the Rust workload. The probe opens the private SQLite VFS in RAM, seeds a development clock, and checks a UTC validity interval on the timer-only Arti runtime. The historical session workload has its own preparation and image.

## Reproduce the build

Use the Windows lab's pinned Rust nightly, registry cache, ESP-IDF environment and RISC-V GCC. Python 3.13 supplies the preparation and host drivers. The existing session preparation accepts a pinned upstream Arti checkout. An existing verified #045 source copy also works with `--from-prepared`. Each command below runs from the experiment directory.

```powershell
python -B prepare.py D:/new-platform-lab --source D:/path/to/pinned/arti
python -B prepare.py D:/new-platform-lab --verify-only
python -B build.py D:/new-platform-lab --fault
python -B build.py D:/new-platform-lab
python -B audit_link.py ordinary D:/new-platform-lab/matched/ordinary/arti_runtime_probe.elf
python -B audit_link.py fault D:/new-platform-lab/matched/fault/arti_runtime_probe.elf
```

The generated lockfile pins both getrandom families. Preparation checks the rand 0.8.8 registry archive and selects its upstream no-fork implementation on ESP-IDF. The core adapter compiles against the frozen declarations under `contracts`. Neither the standalone build nor its tests require a SimpleGo checkout.

## Host regression

Use nightly-2026-10-19. Each disposable run owns its Cargo output directory to isolate rebuilt negative controls. Set `LIBSQLITE3_FLAGS=-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5`. The driver uses Windows GCC for the health children and the compile-only adapter, and MSVC for the Rust integration executable.

```powershell
python -B test_host.py D:/new-platform-lab D:/new-disposable-host-test
```

The host driver builds the checked ESP-IDF getrandom backends in an isolated workspace. It primes both real ThreadRng caches, injects a stuck source and checks process termination. It separately restores the real Windows RNG backends, ambient clock reads and stale-result publication. The release target uses the ordinary registry backends with final-link interception.

## Device and independent replay

The board driver uses one loader connection for identification, installed application verification, private partition read, factory application write and reset into the validated probe. The `fault`, `ordinary` and `verify` steps share one private output directory. Supply the verified #045 recovery directory and previous private chip identity log. The last step reads the entire partition again and boots the installed ordinary image. New device captures need the current hardware handoff and COM8 reservation.

For offline replay, extract `evidence/049-targets.zip` and run the following commands. The verifier checks image/ELF pairing, UART sequence and the recorded hashes. The recorded hashes bind the published captures to this review. UART has no device signature.

```powershell
python -B replay.py ordinary D:/extracted/ordinary evidence/ordinary.raw
python -B replay.py fault D:/extracted/fault evidence/fault.raw
python -B test_replay.py D:/extracted
```
