"""#178: what must not get into the repository.

  python ci/guards.py BASE          BASE: the commit the changes are compared with
  python ci/guards.py BASE --allow  (on a developer's machine) rewrites ci/guards_allow.json from the current hits, to be read line by line

Checks: prebuilt/archive.cmake is well formed; the upstream patch has its blob; no archive, capture or key file is tracked; the added lines of
the changes hold no private address, hardware address, onion name, private key, server address or e-mail address. A hit is named by file,
line and rule only, never by its text. Known harmless hits (test fixtures of upstream code) are listed by the SHA-256 of their text."""
import hashlib
import ipaddress
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ALLOW = Path(__file__).resolve().parent / "guards_allow.json"
UPSTREAM = ("experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch", "b9ffc61c83346f03549d64918f9643ff5f71d6a9")
CMAKE = "components/simplego_tor/prebuilt/archive.cmake"
FORBIDDEN = re.compile(r"\.(a|pcap|pcapng|cap|uart|pem|key|der|p12|pfx|jks|keystore)$|(^|/)id_(rsa|ed25519|ecdsa)$|\.private\.json$", re.I)
DOC_NETS = [ipaddress.ip_network(x) for x in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "127.0.0.0/24")]
RULES = {
    "IPv4 address": re.compile(rb"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\w.])"),
    "hardware address": re.compile(rb"(?<![\w:-])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![\w:-])"),
    "onion name": re.compile(rb"(?<![a-z2-7])[a-z2-7]{56}\.onion"),
    "private key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "server address with a key": re.compile(rb"(?:smp|xftp)://[A-Za-z0-9_=-]{20,}[@:]"),
    "e-mail address": re.compile(rb"[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b)(?!anthropic\.com\b)(?!users\.noreply\.github\.com\b)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:com|net|org|de|io|at|ch|eu)\b"),
    "Wi-Fi name or password": re.compile(rb"CONFIG_\w*(?:SSID|PASSWORD|PASSPHRASE)\w*=\"[^\"]+\""),
}


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=True).stdout


def harmless(rule, text):
    if rule != "IPv4 address":
        return False
    ip = ipaddress.ip_address(text.decode())
    return ip in (ipaddress.ip_address("0.0.0.0"), ipaddress.ip_address("255.255.255.255"), ipaddress.ip_address("255.255.255.0")) or any(ip in n for n in DOC_NETS)


def added_lines(base):
    """(file, line number, bytes) of every line the changes add; a binary file that is new or changed, whole."""
    names = git("diff", "--name-only", "--diff-filter=ACMR", "-z", base, "HEAD").decode().split("\0")
    for name in filter(None, names):
        diff = git("diff", "--unified=0", "--no-renames", "--no-color", base, "HEAD", "--", name)
        if b"\nBinary files " in diff:
            yield name, 0, git("show", f"HEAD:{name}")
            continue
        at = 0
        hunk = False
        for line in diff.split(b"\n"):
            m = re.match(rb"@@ -\S+ \+(\d+)", line)
            if m:
                at, hunk = int(m[1]), True
            elif hunk and line.startswith(b"+"):
                yield name, at, line[1:]
                at += 1


def hits(base):
    for name, at, line in added_lines(base):
        for rule, rx in RULES.items():
            for m in rx.finditer(line):
                if not harmless(rule, m[0]):
                    yield name, at, rule, hashlib.sha256(m[0]).hexdigest()


def cmake_faults():
    text = (REPO / CMAKE).read_text(encoding="utf-8")
    code = [x.strip() for x in text.splitlines() if x.strip() and not x.lstrip().startswith("#")]
    found = {}
    for line in code:
        m = re.fullmatch(r'set\((SIMPLEGO_TOR_PREBUILT_(?:VERSION|FILE|SHA256)) "([^"]*)"\)', line)
        if not m or m[1] in found:
            return ["a line that is not one of the three pins, or a pin twice"]
        found[m[1][len("SIMPLEGO_TOR_PREBUILT_"):]] = m[2]
    out = []
    if set(found) != {"VERSION", "FILE", "SHA256"}:
        return ["not all three pins"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", found["VERSION"]):
        out.append("the version is not x.y.z")
    if found["FILE"] != f"libsimplego_tor-{found['VERSION']}-esp32p4-idf6.1.1.a":
        out.append("the file name does not fit the version")
    if not re.fullmatch(r"[0-9a-f]{64}", found["SHA256"]):
        out.append("the SHA-256 is not 64 hex digits")
    return out


def main():
    base = sys.argv[1]
    allow = json.loads(ALLOW.read_text()) if ALLOW.exists() else {"files": {}, "values": {}}
    faults = [f"{CMAKE}: {x}" for x in cmake_faults()]
    blob = git("rev-parse", f"HEAD:{UPSTREAM[0]}").decode().strip()
    if blob != UPSTREAM[1]:
        faults.append(f"{UPSTREAM[0]}: blob {blob}, not {UPSTREAM[1]}")
    for name in filter(None, git("ls-tree", "-r", "-z", "--name-only", "HEAD").decode().split("\0")):
        if FORBIDDEN.search(name) and allow["files"].get(name) != git("rev-parse", f"HEAD:{name}").decode().strip():
            faults.append(f"{name}: an archive, capture or key file")
    found = list(hits(base))
    if "--allow" in sys.argv:
        for name, at, rule, h in found:
            allow["values"].setdefault(name, []).append(h)
            print(f"{name}:{at}: {rule}")
        allow["values"] = {k: sorted(set(v)) for k, v in sorted(allow["values"].items())}
        ALLOW.write_text(json.dumps(allow, indent=1) + "\n", newline="\n")
        return 0
    faults += [f"{name}:{at}: {rule}" for name, at, rule, h in found if h not in allow["values"].get(name, [])]
    for x in faults:
        print(f"FAIL {x}")
    print(f"guards: {len(faults)} fault(s)")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
