"""#092 publication privacy check (run before every push).

Checks every file the branch adds or changes against BASE (default 9561e50)
plus the staged files, for:
  - everything privacy090.py collects (the #090, #088 and #086 private
    folders: credentials, relay names, onion names, keys and URIs,
    invitation links, IPv4, MAC, relay fingerprints, ed25519 identities and
    Guard or first-hop hashes),
  - the same in the #092 private folder (UART captures with "SG92 LINK"
    rows, receipts, CLI logs) and in D:/t92 (stock Arti state, build logs),
  - message tokens ("t092-"), CLI profile files, loose IPv4 and MAC literals.
Exit status 1 and the offending path (never the value) on a hit.

usage: privacy092.py PRIVATE_092 PRIVATE_090 PRIVATE_088 PRIVATE_086 [DIR ...] [--base=REV]
(#095: pass the #095 private folder as a DIR)
"""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-eth"))
import privacy088 as p88  # noqa: E402

LINK = re.compile(rb"SG92 LINK(?:FULL)? (\S+)")
TOKEN = re.compile(rb"t092-[0-9a-f]{12}")


def links(root):
    found = set()
    for path in root.rglob("*.uart"):
        for link in LINK.findall(path.read_bytes()):
            found.add(link)
            found |= {p for p in re.split(rb"[#/?=&]", link) if len(p) >= 16}
    return found


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--base")]
    rev = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--base=")), "9561e50")
    if len(args) < 4:
        sys.exit(__doc__)
    repo = HERE.parents[1]
    p092, p090, p088, p086 = (Path(a) for a in args[:4])
    extra = [Path(a) for a in args[4:]]
    secret = (p88.privacy086.needles([p086]) | p88.local_needles([p092, p090, p088, *extra]) | links(p092)) \
        - p88.privacy086.PUBLIC
    # The #092 relay list and the private relay fragment (the same relays as #086, checked again).
    for relay in json.loads((p092 / "relays.json").read_text()).values():
        for key, value in relay.items():
            if key != "name" and isinstance(value, str) and len(value) >= 6:
                secret.add(value.encode())
                secret |= {p.encode() for p in re.split(r"[@,/:#?=&]", value) if len(p) >= 12}
    secret.add((p092 / "relay-dns.defaults").read_text().split("=", 1)[1].strip().strip('"').encode())
    # #095: a private folder among the extra ones may hold a relay list (relays*.json)
    # and the home relay's onion name (home-onion.txt): their values are needles too.
    for folder in extra:
        for path in folder.glob("relays*.json") if folder.is_dir() else []:
            for relay in json.loads(path.read_text()).values():
                for key, value in relay.items():
                    if key != "name" and isinstance(value, str) and len(value) >= 6:
                        secret.add(value.encode())
                        secret |= {p.encode() for p in re.split(r"[@,/:#?=&]", value) if len(p) >= 12}
        onion = folder / "home-onion.txt"
        if onion.is_file():
            name = onion.read_text().strip()
            secret |= {name.encode(), name.split(".")[0].encode()}
    secret -= p88.privacy086.PUBLIC
    for folder in (p092, p090, p088):
        log = Path(json.loads((folder / "app.json").read_text())["identity_log"])
        secret |= set(p88.base.MAC.findall(log.read_bytes()))
    bad = count = 0
    for name, data in p88.published(repo, rev):
        count += 1
        hits = [n for n in secret if n in data]
        loose = [ip for ip in p88.base.IPV4.findall(data)
                 if ip not in p88.privacy086.ALLOWED_IPV4 and not ip.startswith(p88.privacy086.DOC_NETS) and not name.endswith(".lock")]
        loose_mac = p88.base.MAC.findall(data)
        tokens = TOKEN.findall(data) if not name.endswith("privacy092.py") else []
        profile = name.endswith((".db", ".db-wal", ".db-shm", ".uart")) or "/cli/" in name
        if hits or loose or loose_mac or tokens or profile:
            bad += 1
            print(f"FAIL {name}: {len(hits)} private value(s), {len(loose)} IPv4 literal(s), {len(loose_mac)} MAC literal(s), "
                  f"{len(tokens)} message token(s){', private file type' if profile else ''}")
    print(f"privacy092: {count} published file(s) since {rev}, {len(secret)} needle(s), {bad} failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
