"""#080 publication privacy check: scan the staged tree for private values.

Needles come from the private campaign folder: the Wi-Fi credentials, the
board identity log (MACs), and every IPv4 address, MAC address and relay
identity (40-hex RSA fingerprint, 43-char base64 Ed25519 key) found in the raw
UART captures and host measurement outputs. The staged files are also scanned
for any IPv4 or MAC literal outside a small allowlist. Exit status 1 and the
offending path (never the value) on a hit.

usage: privacy080.py PRIVATE_080 [EXTRA_PRIVATE_DIR ...]
"""
import json
from pathlib import Path
import re
import subprocess
import sys

IPV4 = re.compile(rb"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
MAC = re.compile(rb"(?i)(?<![0-9a-f:])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f:])")
FPR = re.compile(rb"(?i)(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])")
ED = re.compile(rb"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{43}(?![A-Za-z0-9+/])")
# Literals that may appear in public text: unspecified, loopback, documentation
# examples and the netmask/broadcast forms used in code.
ALLOWED_IPV4 = {b"0.0.0.0", b"127.0.0.1", b"255.255.255.255", b"255.255.255.0",
                b"192.0.2.1", b"198.51.100.1", b"203.0.113.1", b"100.64.0.0", b"240.0.0.0"}


def needles(private_dirs):
    found = set()
    for root in private_dirs:
        app = root / "app.json"
        if app.exists():
            cfg = json.loads(app.read_text())
            wifi = json.loads(Path(cfg["credentials"]).read_bytes())
            found |= {v.encode() for v in (wifi["ssid"], wifi["password"]) if v}
            found |= set(MAC.findall(Path(cfg["identity_log"]).read_bytes()))
        for path in root.rglob("*"):
            if not path.is_file() or path.stat().st_size > 64 << 20 or path.suffix in (".bin", ".elf", ".map", ".a"):
                continue
            data = path.read_bytes()
            found |= {ip for ip in IPV4.findall(data) if ip not in ALLOWED_IPV4}
            found |= set(MAC.findall(data))
            if path.suffix in (".uart", ".log", ".txt", ".jsonl") or path.name.startswith("pc"):
                found |= set(FPR.findall(data)) | set(ED.findall(data))
    variants = set()
    for n in found:
        variants |= {n, n.lower(), n.upper(), n.replace(b":", b"-"), n.replace(b"-", b":")}
    return {v for v in variants if len(v) >= 6}


def staged(repo):
    names = subprocess.check_output(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
                                    cwd=repo).decode().strip("\0").split("\0")
    for name in filter(None, names):
        yield name, subprocess.check_output(["git", "show", f":{name}"], cwd=repo)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    repo = Path(__file__).resolve().parents[2]
    secret = needles([Path(p) for p in sys.argv[1:]])
    bad = 0
    count = 0
    for name, data in staged(repo):
        count += 1
        hits = [n for n in secret if n in data]
        loose = [ip for ip in IPV4.findall(data) if ip not in ALLOWED_IPV4 and not name.endswith(".lock")]
        loose_mac = MAC.findall(data)
        if hits or loose or loose_mac:
            bad += 1
            print(f"FAIL {name}: {len(hits)} private value(s), {len(loose)} IPv4 literal(s), {len(loose_mac)} MAC literal(s)")
    print(f"privacy080: {count} staged file(s), {len(secret)} needle(s), {bad} failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
