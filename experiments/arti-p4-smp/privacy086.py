"""#086 publication privacy check (run before every push).

Everything privacy082.py checks (credentials, MACs, IPv4 literals, relay
identities and Guard hashes from the private captures), plus:
  - the SMP relay names, onion names, keys and URIs of relays.json,
  - every invitation link in the private captures (SG86 LINK rows) and its
    parts after the fragment mark,
  - the CLI profile folders are never staged.
Exit status 1 and the offending path (never the value) on a hit.

usage: privacy086.py PRIVATE_086 [EXTRA_PRIVATE_DIR ...]
"""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-warm"))
sys.path.insert(0, str(HERE.parent / "arti-p4-bootstrap"))
import privacy080 as base  # noqa: E402
import privacy082  # noqa: E402

LINK = re.compile(rb"SG86 LINK(?:FULL)? (\S+)")
# Public literals in test code: a public resolver as an IPv4 exit target, documentation ranges.
ALLOWED_IPV4 = base.ALLOWED_IPV4 | {b"1.1.1.1"}
DOC_NETS = (b"192.0.2.", b"198.51.100.", b"203.0.113.")
# Public on purpose: our own relay's DNS name, named in the archived assignment #086.
# Its key, its onion address and every other relay value stay needles.
PUBLIC = {b"smp.simplego.dev"}


def needles(private_dirs):
    found = privacy082.needles(private_dirs)
    for root in private_dirs:
        relays = root / "relays.json"
        if relays.exists():
            for relay in json.loads(relays.read_text()).values():
                # "name" is our own label for the relay (the project name), not an address or key.
                for key, value in relay.items():
                    if key == "name":
                        continue
                    if isinstance(value, str) and len(value) >= 6:
                        found.add(value.encode())
                        found |= {p.encode() for p in re.split(r"[@,/:#?=&]", value) if len(p) >= 12}
        for path in root.rglob("*.uart"):
            for link in LINK.findall(path.read_bytes()):
                found.add(link)
                found |= {p for p in re.split(rb"[#/?=&]", link) if len(p) >= 16}
    return found


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    repo = HERE.parents[1]
    secret = needles([Path(p) for p in sys.argv[1:]]) - PUBLIC
    bad = count = 0
    for name, data in base.staged(repo):
        count += 1
        hits = [n for n in secret if n in data]
        loose = [ip for ip in base.IPV4.findall(data)
                 if ip not in ALLOWED_IPV4 and not ip.startswith(DOC_NETS) and not name.endswith(".lock")]
        loose_mac = base.MAC.findall(data)
        profile = name.endswith((".db", ".db-wal", ".db-shm")) or "/cli/" in name
        if hits or loose or loose_mac or profile:
            bad += 1
            print(f"FAIL {name}: {len(hits)} private value(s), {len(loose)} IPv4 literal(s), "
                  f"{len(loose_mac)} MAC literal(s){', CLI profile' if profile else ''}")
    print(f"privacy086: {count} staged file(s), {len(secret)} needle(s), {bad} failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
