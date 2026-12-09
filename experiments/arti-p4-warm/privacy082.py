"""#082 publication privacy check (run before every push).

Everything privacy080.py checks (credentials, MACs from the identity log,
every IPv4/MAC/relay identity in the private captures, loose IPv4/MAC
literals in the staged files), plus:
  - host twin outputs (*.out, *.err) are scanned for relay identities too,
  - the private Guard fingerprints and first-hop hashes (64-hex values of the
    "hash" and "first_hop" fields in SG82/P4TOR rows) must not be published.
Exit status 1 and the offending path (never the value) on a hit.

usage: privacy082.py PRIVATE_082 [EXTRA_PRIVATE_DIR ...]
"""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-bootstrap"))
import privacy080 as base  # noqa: E402

HASHES = re.compile(rb'"(?:hash|first_hop)":"([0-9a-f]{64})"')


def needles(private_dirs):
    found = base.needles(private_dirs)
    for root in private_dirs:
        for path in root.rglob("*"):
            if not path.is_file() or path.stat().st_size > 64 << 20 or path.suffix not in (".out", ".err", ".uart"):
                continue
            data = path.read_bytes()
            found |= set(base.FPR.findall(data)) | set(base.ED.findall(data)) | set(HASHES.findall(data))
    return found


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    repo = HERE.parents[1]
    secret = needles([Path(p) for p in sys.argv[1:]])
    bad = count = 0
    for name, data in base.staged(repo):
        count += 1
        hits = [n for n in secret if n in data]
        loose = [ip for ip in base.IPV4.findall(data) if ip not in base.ALLOWED_IPV4 and not name.endswith(".lock")]
        loose_mac = base.MAC.findall(data)
        if hits or loose or loose_mac:
            bad += 1
            print(f"FAIL {name}: {len(hits)} private value(s), {len(loose)} IPv4 literal(s), {len(loose_mac)} MAC literal(s)")
    print(f"privacy082: {count} staged file(s), {len(secret)} needle(s), {bad} failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
