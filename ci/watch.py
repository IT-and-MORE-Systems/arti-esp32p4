"""#181: is there something known against the code we build on?

  python ci/watch.py TREE ADVISORY_DB [--tree-crates FILE]   the whole watch (TREE: ci/arti_tree.py build; ADVISORY_DB: a clone of rustsec/advisory-db)
  python ci/watch.py --selftest ADVISORY_DB                  without a network: the matching itself, with made-up versions

Ends with 1 if anything is found that ci/watch_allow.json does not set aside. What it asks:
  1. every crate of Cargo.lock, by name and version, against RustSec. Crates patched by path (p4-deps/) have no registry source in Cargo.lock, and
     cargo-audit passes over such crates; here the source is not looked at. The published name and version of each vendored crate in
     arti-tree.json is checked as well, in case the lock names another one.
  2. an Arti release above ours, and whether its change log speaks of security.
  3. a release above ours of the C code in the archive (zstd, SQLite), what OSV lists for ours, a newer ESP-IDF, and ESP-IDF's published advisories for our version.
     (ring's C and assembler code is covered by 1: its advisories are RustSec's.)

An entry of watch_allow.json: {"id", "reason", "added", "expires"}; it holds for at most 90 days, then the run is red again. An entry that
nothing needs any more is named. Unmaintained crates and notices are listed and do not make the run red."""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = json.loads((HERE / "arti-tree.json").read_text())
ALLOW = HERE / "watch_allow.json"
ARCHIVE_TREE = ["tree", "--locked", "-p", "p4-tor", "--features", "board", "--target", "riscv32imafc-esp-espidf", "-e", "normal", "--prefix", "none", "-f", "{p}"]
IDF = (6, 1, 1)
MAX_DAYS = 90


def version(s):
    """A semver as something to compare: a pre-release comes before its release, build data is left out."""
    core, _, pre = s.split("+")[0].strip().partition("-")
    n = [int(x) for x in core.split(".")]
    n += [0] * (3 - len(n))
    ids = [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in pre.split(".")] if pre else []
    return tuple(n), not pre, ids


def matches(v, req):
    """Whether version `v` is in a RustSec requirement such as ">= 4.1.4, < 4.2.0" or "^0.3"."""
    v = version(v)
    for part in req.split(","):
        m = re.fullmatch(r"\s*(>=|<=|>|<|=|\^|~)?\s*([0-9][^\s]*)\s*", part)
        if not m:
            raise ValueError(f"requirement {req!r}")
        op, given = m[1] or "^", m[2]
        w = version(given)
        if op in ("^", "~"):
            parts = [int(x) for x in given.split("+")[0].split("-")[0].split(".")]
            if op == "~":
                k = min(1, len(parts) - 1)
            else:
                k = next((i for i, x in enumerate(parts) if x), len(parts) - 1)
            top = parts[:k] + [parts[k] + 1]
            ok = v >= w and v < (tuple(top + [0] * (3 - len(top))), False, [])
        else:
            ok = {">=": v >= w, "<=": v <= w, ">": v > w, "<": v < w, "=": v == w}[op]
        if not ok:
            return False
    return True


def advisories(db):
    out = {}
    files = sorted((Path(db) / "crates").glob("*/RUSTSEC-*.md"))
    for f in files:
        text = f.read_text(encoding="utf-8")
        d = tomllib.loads(text.split("```toml", 1)[1].split("```", 1)[0])
        a, ver = d["advisory"], d.get("versions", {})
        if a.get("withdrawn"):
            continue
        title = re.search(r"^# (.+)$", text, re.M)
        out.setdefault(a["package"], []).append({
            "id": a["id"], "date": str(a["date"]), "kind": a.get("informational", "vulnerability"), "title": title[1] if title else "",
            "fine": ver.get("patched", []) + ver.get("unaffected", []), "affected": d.get("affected", {})})
    if len(files) < 500:
        raise SystemExit(f"FAIL only {len(files)} advisories in {db}: not the database")
    return out


def against(crates, db):
    """[(advisory, name, version)] for `crates`, a set of (name, version)."""
    return [(a, n, v) for n, v in sorted(crates) for a in db.get(n, []) if not any(matches(v, r) for r in a["fine"])]


def lock_crates(tree):
    """(every (name, version) of Cargo.lock, those without a registry source)."""
    lock = tomllib.loads((Path(tree) / "Cargo.lock").read_text(encoding="utf-8"))
    every = {(p["name"], p["version"]) for p in lock["package"]}
    return every, {(p["name"], p["version"]) for p in lock["package"] if "source" not in p}


def archive_crates(tree, given):
    text = Path(given).read_text() if given else subprocess.run(["cargo", *ARCHIVE_TREE], cwd=tree, check=True, capture_output=True, text=True).stdout
    return {(m[1], m[2]) for m in re.finditer(r"^(\S+) v(\S+)", text, re.M)}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "dependency-watch/1"}), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def tags(repo, pattern, rx):
    """The releases among the tags of `repo`: (numbers, tag), sorted."""
    out = subprocess.run(["git", "ls-remote", "--tags", "--refs", repo, pattern], check=True, capture_output=True, text=True, timeout=120).stdout
    found = [(tuple(int(x) for x in m[1].split(".")), m[0]) for m in (re.fullmatch(rx, t.split("refs/tags/")[-1]) for t in out.split("\n")) if m]
    if not found:
        raise SystemExit(f"FAIL no release tag found in {repo}")
    return sorted(found)


def newer(name, repo, pattern, rx, ours):
    return [(f"{name}-{'.'.join(map(str, n))}", t) for n, t in tags(repo, pattern, rx) if n > ours]


def arti():
    ours = tuple(int(x) for x in PIN["tag"].removeprefix("arti-v").split("."))
    new = newer("arti", PIN["repo"], "arti-v*", r"arti-v(\d+\.\d+\.\d+)", ours)
    out = []
    if new:
        log = get(f"{PIN['repo'].removesuffix('.git')}/-/raw/{new[-1][1]}/CHANGELOG.md")
        for i, _tag in new:
            m = re.search(rf"^# Arti {re.escape(i[5:])}\b.*?(?=^# Arti |\Z)", log, re.M | re.S)
            part = m[0] if m else ""
            hits = sorted(set(re.findall(r"TROVE-\d+-\d+|RUSTSEC-\d+-\d+|CVE-\d+-\d+", part)) | ({"the word \"security\""} if re.search(r"\bsecurity\b", part, re.I) else set()))
            out.append((i, "its change log names: " + ", ".join(hits) if hits else ("no word of security in its change log" if part else "its change log was not found")))
    return out


def osv(name, repo, ours):
    """What OSV lists for this version of a C library that has no advisories of its own kind (asked by the upstream repository's name)."""
    out = {}
    for tag in {ours, "v" + ours, "version-" + ours}:
        q = json.dumps({"version": tag, "package": {"name": repo, "ecosystem": "GIT"}}).encode()
        with urllib.request.urlopen(urllib.request.Request("https://api.osv.dev/v1/query", data=q, headers={"User-Agent": "dependency-watch/1", "Content-Type": "application/json"}), timeout=60) as r:
            for v in json.load(r).get("vulns", []):
                out[v["id"]] = (v["id"], f"{name} {ours}", (v.get("summary") or v.get("details", "").split("\n")[0])[:160], "in the archive")
    return sorted(out.values())


def idf_advisories():
    """ESP-IDF's advisories whose lines name our branch and a repaired version above ours, or none; and those with no line for our branch."""
    rows = json.loads(get("https://api.github.com/repos/espressif/esp-idf/security-advisories?per_page=100"))
    if not rows:
        raise SystemExit("FAIL no ESP-IDF advisory listed")
    ours, no_line = [], []
    num = lambda s: [tuple(int(x) for x in m.split(".")) for m in re.findall(r"\d+\.\d+(?:\.\d+)?", s or "")]
    for a in rows:
        lines = [v for v in a["vulnerabilities"] if any(n[:2] == IDF[:2] for n in num(v["vulnerable_version_range"]) + num(v["patched_versions"]))]
        what = f"{a['severity']}: {a['summary']}"
        if not lines:
            no_line.append((a["ghsa_id"], a["published_at"][:10], what))
        elif any(not (fixed := [n for n in num(v["patched_versions"]) if n[:2] == IDF[:2]]) or min(fixed) + (0,) * (3 - len(min(fixed))) > IDF for v in lines):
            ours.append((a["ghsa_id"], what))
    return ours, no_line


def allowed(today, found, entries):
    """(ids set aside, faults of the list)."""
    ok, faults = {}, []
    for e in entries:
        added, expires = datetime.date.fromisoformat(e["added"]), datetime.date.fromisoformat(e["expires"])
        if not e.get("reason", "").strip():
            faults.append(f"{e['id']}: set aside without a reason")
        elif added > today or (expires - added).days > MAX_DAYS:
            faults.append(f"{e['id']}: set aside for more than {MAX_DAYS} days")
        elif expires < today:
            faults.append(f"{e['id']}: its entry ended on {expires}")
        else:
            ok[e["id"]] = e
            if e["id"] not in found:
                print(f"note: nothing found for the entry {e['id']} any more")
    return ok, faults


def selftest(db):
    adv = advisories(db)
    # The trap: a lock file as it looks for a crate patched by path. A tool that goes by the source passes over it.
    lock = '[[package]]\nname = "ring"\nversion = "0.16.20"\n\n[[package]]\nname = "tokio"\nversion = "1.8.0"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n'
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "Cargo.lock").write_text(lock)
        every, unsourced = lock_crates(d)
    assert unsourced == {("ring", "0.16.20")} and {n for _, n, _ in against(every, adv)} == {"ring", "tokio"}
    # A vendored crate as Cargo.lock shows it: no source. Made-up old versions of crates we patch by path or build on.
    old = {("ring", "0.16.20"), ("rand", "0.8.5"), ("zstd-sys", "2.0.1"), ("tokio", "1.8.0"), ("curve25519-dalek", "4.1.2")}
    hit = {n for _, n, _ in against(old, adv)}
    assert {"ring", "tokio", "curve25519-dalek"} <= hit, hit
    assert all(matches(v, r) == want for v, r, want in [
        ("4.1.4", ">= 4.1.4, < 4.2.0", True), ("5.0.0", ">= 5.1.0", False), ("5.0.0-rc.1", ">= 5.0.0", False), ("0.3.9", "^0.3", True), ("0.4.0", "^0.3", False),
        ("1.2.9", "~1.2", True), ("1.3.0", "~1.2", False), ("2.1.2+zstd.1.5.7", ">= 2.1.2", True), ("0.0.4", "^0.0.3", False), ("1.0.0-beta.2", "> 1.0.0-beta.11", False)])
    day = datetime.date(2030, 1, 1)
    e = lambda added, expires, reason="made up": {"id": "X-1", "reason": reason, "added": added, "expires": expires}
    assert allowed(day, {"X-1"}, [e("2029-12-01", "2030-02-01")])[0] and not allowed(day, {"X-1"}, [e("2029-12-01", "2030-02-01")])[1]
    for bad in (e("2029-12-01", "2029-12-31"), e("2029-12-01", "2030-03-02"), e("2029-12-01", "2030-02-01", " ")):
        ok, faults = allowed(day, {"X-1"}, [bad])
        assert not ok and faults, bad
    print("PASS the matching finds made-up old versions, with and without a registry source, and an entry ends")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tree")
    p.add_argument("db", nargs="?")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--tree-crates", help="the output of the cargo tree call, if cargo is elsewhere")
    a = p.parse_args()
    if a.selftest:
        return selftest(a.tree)
    adv = advisories(a.db)
    every, unsourced = lock_crates(a.tree)
    vendored = {(c["name"], c["version"]) for c in PIN["crates"]}
    in_archive = archive_crates(a.tree, a.tree_crates)
    crates = every | vendored
    red, listed = [], []
    for x, n, v in against(crates, adv):
        where = "in the archive" if (n, v) in in_archive or (n, v) in vendored and any(m == n for m, _ in in_archive) else "not in the archive (tests, tools, other targets)"
        only = ", ".join(f"{k}: {' '.join(w) if isinstance(w, list) else w}" for k, w in x["affected"].items() if k in ("arch", "os"))
        row = (x["id"], f"{n} {v}", f"{x['kind']}, {x['date']}: {x['title']}" + (f" ({only} only)" if only else ""), where)
        (listed if x["kind"] in ("unmaintained", "notice") else red).append(row)
    zstd = tuple(int(x) for x in next(c for c in PIN["crates"] if c["name"] == "zstd-sys")["version"].split("+zstd.")[1].split("."))
    sql = re.search(r'define SQLITE_VERSION\s+"([\d.]+)"', (Path(a.tree) / "p4-deps/libsqlite3-sys-0.39.1/sqlite3/sqlite3.c").read_text(encoding="utf-8", errors="replace"))[1]
    red += [(i, "Arti " + PIN["tag"], "a newer release; " + what, "in the archive") for i, what in arti()]
    red += [(i, "zstd " + ".".join(map(str, zstd)), "a newer release", "in the archive") for i, _ in newer("zstd", "https://github.com/facebook/zstd", "v*", r"v(\d+\.\d+\.\d+)", zstd)]
    red += [(i, "SQLite " + sql, "a newer release", "in the archive") for i, _ in newer("sqlite", "https://github.com/sqlite/sqlite", "version-3*", r"version-(\d+\.\d+\.\d+)", tuple(map(int, sql.split("."))))]
    red += osv("zstd", "github.com/facebook/zstd", ".".join(map(str, zstd))) + osv("SQLite", "github.com/sqlite/sqlite", sql)
    idf = ".".join(map(str, IDF))
    red += [(i, "ESP-IDF " + idf, "a newer release of our branch or above", "the archive is built with it") for i, _ in newer("esp-idf", "https://github.com/espressif/esp-idf", "v*", r"v(\d+\.\d+(?:\.\d+)?)", IDF)]
    ours, no_line = idf_advisories()
    red += [(i, "ESP-IDF " + idf, what, "the device's firmware") for i, what in ours]
    entries = json.loads(ALLOW.read_text(encoding="utf-8"))
    ok, faults = allowed(datetime.date.today(), {r[0] for r in red}, entries)
    out = ["## Watch", "", f"{len(crates)} crates by name and version, {len(unsourced | vendored)} of them without a registry source; {len(in_archive)} in the archive.", ""]
    table = lambda rows: ["| Id | What | About | Where |", "| --- | --- | --- | --- |"] + ["| " + " | ".join(c.replace("|", "/") for c in r) + " |" for r in rows] + [""]
    todo = [r for r in red if r[0] not in ok]
    out += ["### Found", ""] + (table(todo) if todo else ["Nothing.", ""])
    aside = [(r[0], r[1], f"until {ok[r[0]]['expires']}: {ok[r[0]]['reason']}", r[3]) for r in red if r[0] in ok]
    out += ["### Set aside", ""] + (table(aside) if aside else ["Nothing.", ""])
    out += [f"- **The list of what is set aside:** {f}" for f in faults]
    out += ["", "### Not red: unmaintained crates and notices", ""] + (table(listed) if listed else ["None.", ""])
    out += ["### Not red: ESP-IDF advisories that name no 6.1 version", ""] + [f"- {i} ({d}): {w}" for i, d, w in no_line]
    text = "\n".join(out) + "\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    return 1 if todo or faults else 0


if __name__ == "__main__":
    sys.exit(main())
