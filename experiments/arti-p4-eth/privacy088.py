"""#088 publication privacy check (run before every push).

Checks every file the branch adds or changes against BASE (default fc2b930)
plus the staged files, for:
  - everything privacy086.py collects from the #086 private folder
    (Wi-Fi record, MACs, IPv4 literals, relay identities, Guard hashes,
    relay values, invitation links),
  - every IPv4, MAC, relay fingerprint, ed25519 identity and Guard or
    first-hop hash in the #088 private folder (UART captures, receipts) and
    in the host twin's outputs (D:/t88/twin),
  - loose IPv4 and MAC literals in the published files.
The DHCP rows of the board never carry values (field names and option codes
only), so nothing of the DHCP exchange can be published by them.
Exit status 1 and the offending path (never the value) on a hit.

usage: privacy088.py PRIVATE_088 PRIVATE_086 [TWIN_DIR] [--base REV]
"""
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-smp"))
sys.path.insert(0, str(HERE.parent / "arti-p4-warm"))
sys.path.insert(0, str(HERE.parent / "arti-p4-bootstrap"))
import privacy080 as base  # noqa: E402
import privacy082  # noqa: E402
import privacy086  # noqa: E402

SCAN = (".uart", ".out", ".err", ".log", ".json", ".txt")


def local_needles(dirs):
    found = set()
    for root in dirs:
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in SCAN or path.stat().st_size > 64 << 20:
                continue
            data = path.read_bytes()
            found |= {ip for ip in base.IPV4.findall(data) if ip not in privacy086.ALLOWED_IPV4}
            found |= set(base.MAC.findall(data)) | set(base.FPR.findall(data)) | set(base.ED.findall(data))
            found |= set(privacy082.HASHES.findall(data))
    variants = set()
    for n in found:
        variants |= {n, n.lower(), n.upper(), n.replace(b":", b"-"), n.replace(b"-", b":")}
    return {v for v in variants if len(v) >= 6}


def published(repo, rev):
    names = subprocess.check_output(["git", "diff", "--name-only", "--diff-filter=ACMR", "-z", rev], cwd=repo).decode()
    names += subprocess.check_output(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"], cwd=repo).decode()
    for name in sorted(set(filter(None, names.split("\0")))):
        path = repo / name
        if path.is_file():
            yield name, path.read_bytes()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--base")]
    rev = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--base=")), "fc2b930")
    if len(args) < 2:
        sys.exit(__doc__)
    repo = HERE.parents[1]
    p088, p086 = Path(args[0]), Path(args[1])
    extra = [Path(a) for a in args[2:]]
    secret = (privacy086.needles([p086]) | local_needles([p088, *extra])) - privacy086.PUBLIC
    # The identity log's MAC (board), whatever folder points at it.
    secret |= set(base.MAC.findall(Path(__import__("json").loads((p088 / "app.json").read_text())["identity_log"]).read_bytes()))
    bad = count = 0
    for name, data in published(repo, rev):
        count += 1
        hits = [n for n in secret if n in data]
        loose = [ip for ip in base.IPV4.findall(data)
                 if ip not in privacy086.ALLOWED_IPV4 and not ip.startswith(privacy086.DOC_NETS) and not name.endswith(".lock")]
        loose_mac = base.MAC.findall(data)
        if hits or loose or loose_mac:
            bad += 1
            print(f"FAIL {name}: {len(hits)} private value(s), {len(loose)} IPv4 literal(s), {len(loose_mac)} MAC literal(s)")
    print(f"privacy088: {count} published file(s) since {rev}, {len(secret)} needle(s), {bad} failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
