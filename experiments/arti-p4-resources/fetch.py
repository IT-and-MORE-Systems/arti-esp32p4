"""Populate the locked Cargo registry for profile links and the Windows workload test."""
import argparse
import os
from pathlib import Path
import subprocess

PIN = "nightly-2026-10-19"
TARGET = "riscv32imafc-esp-espidf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    lab = parser.parse_args().lab.resolve(strict=True)
    env = dict(os.environ, RUSTUP_TOOLCHAIN=PIN, CARGO_NET_OFFLINE="false")
    rustc = subprocess.check_output(["rustc", "-vV"], env=env, text=True)
    host = next(line.split()[1] for line in rustc.splitlines() if line.startswith("host:"))
    sysroot = subprocess.check_output(["rustc", "--print", "sysroot"], env=env, text=True).strip()
    library = Path(sysroot) / "lib/rustlib/src/rust/library"
    for manifest, targets in [(lab, [TARGET, host]), (library, [TARGET])]:
        if not (manifest / "Cargo.lock").is_file():
            raise SystemExit(f"Missing {manifest / 'Cargo.lock'} (install pinned rust-src and prepare the lab)")
        command = ["cargo", "fetch", "--locked", "--manifest-path", str(manifest / "Cargo.toml")]
        for target in targets:
            command.extend(["--target", target])
        subprocess.run(command, cwd=lab, env=env, check=True)


if __name__ == "__main__":
    main()
