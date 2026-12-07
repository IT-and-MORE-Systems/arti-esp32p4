"""Run accepted regressions and the real session test with isolated storage."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--negative-copy", action="store_true",
                        help="mutate a disposable verified copy to demonstrate the scheduling regression")
    args = parser.parse_args()
    lab = args.lab.resolve()
    env = dict(os.environ, RUSTUP_TOOLCHAIN="nightly-2026-10-19", CARGO_NET_OFFLINE="true",
               LIBSQLITE3_FLAGS="-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5")
    subprocess.run([sys.executable, "-B", HERE / "prepare.py", lab, "--verify-only"], check=True)
    test = ["cargo", "test", "--locked", "-p", "p4-runtime-probe", "--features", "session-test",
            "--test", "session", "--", "--nocapture"]
    with tempfile.TemporaryDirectory() as state:
        env["ARTI_STATE_TEST_DIR"] = state
        if args.negative_copy:
            file = lab / "crates/arti-client/src/session.rs"
            original = file.read_bytes()
            needle = b"result?.await.map_err(io::Error::other)?"
            if original.count(needle) != 1:
                raise ValueError("unexpected async maintenance implementation")
            file.write_bytes(original.replace(needle, b"futures::executor::block_on(result?).map_err(io::Error::other)?"))
            try:
                run = subprocess.run(test, cwd=lab, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                sys.stdout.buffer.write(run.stdout)
                if run.returncode == 0 or b"maintenance blocked the Tokio heartbeat" not in run.stdout:
                    raise ValueError("negative control did not detect the expected stall")
            finally:
                file.write_bytes(original)
            print("PASS: synchronous substitution failed the heartbeat assertion")
            return
        subprocess.run([sys.executable, "-B", HERE.parent / "arti-p4-state/test_host.py", lab], env=env, check=True)
        for package, features, name in [("tor-guardmgr", "durable-restart-test", "first_use_checkpoint"),
                                        ("tor-circmgr", "device-session", "timeouts::estimator::test::load_estimator")]:
            subprocess.run(["cargo", "test", "--locked", "-p", package, "--features", features,
                            "--lib", name, "--", "--nocapture"], cwd=lab, env=env, check=True)
        subprocess.run(test, cwd=lab, env=env, check=True)
        subprocess.run([*test[:test.index("session")], "review", "--", "--nocapture"],
                       cwd=lab, env=env, check=True)


if __name__ == "__main__":
    main()
