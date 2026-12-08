"""Run the production Rust adapters with ephemeral host-only TLS fixtures."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from channel_fixture import Peer, tls_material

def main():
    lab = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as root:
        path = Path(root)
        tls_material(path)
        subprocess.run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", "private.pem",
                        "-outform", "DER", "-out", "key.der"], cwd=path, check=True)
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:P-256", "-out", "other.pem"], cwd=path, check=True)
        subprocess.run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", "other.pem",
                        "-outform", "DER", "-out", "other.der"], cwd=path, check=True)
        env = dict(os.environ, SG52_FIXTURE=root, RUSTUP_TOOLCHAIN="nightly-2026-10-19")
        suite = ["cargo", "test", "--locked", "-p", "p4-network", "--features", "channel"]
        subprocess.run(suite + ["--no-run"], cwd=lab, env=env, check=True)
        fixtures = []
        try:
            for tag, scenario in (("peer","positive"), ("stalled-link","stalled-link"),
                                  ("reconnect","pending-loss"), ("negative","identity"),
                                  ("twice","channel-loss"), ("no-client","cold")):
                fixtures.append(Peer(path, scenario, tag=tag))
            subprocess.run(suite + ["--", "--nocapture"], cwd=lab, env=env, check=True, timeout=100)
        finally:
            for fixture in fixtures:
                fixture.stop.set()
            for fixture in fixtures:
                fixture.worker.join(42)
        for fixture in fixtures:
            fixture.finish()

if __name__ == "__main__":
    main()
