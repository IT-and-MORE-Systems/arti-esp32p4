"""Run the locked host ownership, corruption, restart and offline constructor regressions."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab",type=Path)
    args = parser.parse_args()
    env = dict(os.environ, RUSTUP_TOOLCHAIN="nightly-2026-10-19", CARGO_NET_OFFLINE="true",
               LIBSQLITE3_FLAGS="-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5")
    with tempfile.TemporaryDirectory() as temp:
        env["ARTI_STATE_TEST_DIR"] = temp
        for options in [
            ["tor-persist","--features","lab-device-state","--lib","device::"],
            ["tor-guardmgr","--features","durable-restart-test","--lib","guard_durable_restart","--","--nocapture"],
            ["p4-runtime-probe","--no-default-features","--features","constructor","--test","workload_host","--test","device_policy"],
        ]:
            subprocess.run(["cargo","test","--locked","-p",*options],cwd=args.lab,env=env,check=True)


if __name__ == "__main__":
    main()
