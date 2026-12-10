"""#090 publication privacy check (run before every push).

Checks every file the branch adds or changes against BASE (default c0c8975)
plus the staged files, for:
  - everything privacy088.py collects (the #086 and #088 private folders),
  - every IPv4, MAC, relay fingerprint, ed25519 identity and Guard or
    first-hop hash in the #090 private folder (UART captures, receipts) and
    in the host twin's outputs (D:/t90/twin, debug logs included),
  - loose IPv4 and MAC literals in the published files.
The clock rows carry no identities: skews, delays and counts only.
Exit status 1 and the offending path (never the value) on a hit.

usage: privacy090.py PRIVATE_090 PRIVATE_088 PRIVATE_086 [TWIN_DIR ...] [--base=REV]
"""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-eth"))
import privacy088 as p88  # noqa: E402


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--base")]
    rev = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--base=")), "c0c8975")
    if len(args) < 3:
        sys.exit(__doc__)
    repo = HERE.parents[1]
    p090, p088, p086 = Path(args[0]), Path(args[1]), Path(args[2])
    extra = [Path(a) for a in args[3:]]
    secret = (p88.privacy086.needles([p086]) | p88.local_needles([p090, p088, *extra])) - p88.privacy086.PUBLIC
    for folder in (p090, p088):
        log = Path(json.loads((folder / "app.json").read_text())["identity_log"])
        secret |= set(p88.base.MAC.findall(log.read_bytes()))
    bad = count = 0
    for name, data in p88.published(repo, rev):
        count += 1
        hits = [n for n in secret if n in data]
        loose = [ip for ip in p88.base.IPV4.findall(data)
                 if ip not in p88.privacy086.ALLOWED_IPV4 and not ip.startswith(p88.privacy086.DOC_NETS) and not name.endswith(".lock")]
        loose_mac = p88.base.MAC.findall(data)
        if hits or loose or loose_mac:
            bad += 1
            print(f"FAIL {name}: {len(hits)} private value(s), {len(loose)} IPv4 literal(s), {len(loose_mac)} MAC literal(s)")
    print(f"privacy090: {count} published file(s) since {rev}, {len(secret)} needle(s), {bad} failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
