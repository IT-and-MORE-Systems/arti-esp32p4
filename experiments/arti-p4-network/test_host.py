"""Run the production Rust adapters with ephemeral host-only TLS fixtures."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from channel_fixture import create

def main():
    lab = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as root:
        path = Path(root)
        subprocess.run(["openssl", "req", "-new", "-x509", "-newkey", "ec",
                        "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "1",
                        "-subj", "/CN=fixture.invalid", "-keyout", "private.pem",
                        "-outform", "DER", "-out", "cert.der"], cwd=path, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", "private.pem",
                        "-outform", "DER", "-out", "key.der"], cwd=path, check=True)
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:P-256", "-out", "other.pem"], cwd=path, check=True)
        subprocess.run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", "other.pem",
                        "-outform", "DER", "-out", "other.der"], cwd=path, check=True)
        env = dict(os.environ, SG52_FIXTURE=root, RUSTUP_TOOLCHAIN="nightly-2026-10-19")
        suite = ["cargo", "test", "--locked", "-p", "p4-network", "--features", "channel"]
        subprocess.run(suite + ["--no-run"], cwd=lab, env=env, check=True)
        fixtures = [create(path), create(path, "stalled-link", stall=True),
                    create(path, "reconnect", reconnect=True)]
        subprocess.run(suite + ["--", "--nocapture"], cwd=lab, env=env, check=True)
        for fixture, errors in fixtures:
            fixture.join(2)
            if fixture.is_alive() or errors:
                raise ValueError("controlled channel fixture failed")

if __name__ == "__main__":
    main()
