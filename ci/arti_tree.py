"""#178: our Arti tree, rebuilt from public sources and the one patch in this folder.

  python ci/arti_tree.py build DEST [--crates DIR] [--component DIR] [--repo URL]
  python ci/arti_tree.py export T82 WORK            (on the lab PC only: writes cumulative.patch again; reads T82, writes nothing into it)

The tree is: the Arti tag (its commit is checked), then the pinned third-party sources of arti-tree.json as published (the ESP component with
Windows line endings, as the lab committed it), then cumulative.patch. The result's git tree hash must be the pinned one, which also checks
every downloaded byte. Without --crates and --component the sources are downloaded from crates.io and the Espressif component registry;
the crates' SHA-256 are pinned. Only git objects and the index are used until the final checkout, so no file passes a line-ending filter."""
import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = json.loads((HERE / "arti-tree.json").read_text())
PATCH = HERE / "cumulative.patch"


def git(repo, *args, data=None):
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.longpaths=true", *args], input=data, capture_output=True)
    if r.returncode:
        raise SystemExit(f"FAIL git {args[0]}: {r.stderr.decode(errors='replace')[-800:]}")
    return r.stdout


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "arti-tree/1"}), timeout=300) as r:
        return r.read()


def crate_files(c, folder):
    name = f"{c['name']}-{c['version']}.crate"
    data = (Path(folder) / name).read_bytes() if folder else fetch(f"https://static.crates.io/crates/{c['name']}/{name.replace('+', '%2B')}")
    if hashlib.sha256(data).hexdigest() != c["sha256"]:
        raise SystemExit(f"FAIL {name}: not the pinned SHA-256")
    top = f"{c['name']}-{c['version']}/"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        return {m.name[len(top):]: t.extractfile(m).read() for m in t.getmembers() if m.isfile() and m.name.startswith(top)}


def component_files(c, folder):
    if folder:
        root = Path(folder)
        files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    else:
        with zipfile.ZipFile(io.BytesIO(fetch(c["url"]))) as z:
            files = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
    crlf = lambda b: b if b"\0" in b else b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return {k: crlf(v) for k, v in files.items()}


def import_sources(repo, crates, component):
    """The third-party files into the index, on top of the tag."""
    entries = []
    for c in PIN["crates"]:
        entries += [(c["to"] + k, v) for k, v in crate_files(c, crates).items() if k not in c["exclude"]]
    c = PIN["component"]
    entries += [(c["to"] + k, v) for k, v in component_files(c, component).items() if k not in c["exclude"]]
    with tempfile.TemporaryDirectory() as d:
        names = []
        for i, (_, v) in enumerate(entries):
            p = Path(d) / str(i)
            p.write_bytes(v)
            names.append(str(p))
        hashes = git(repo, "hash-object", "-w", "--no-filters", "--stdin-paths", data="\n".join(names).encode()).decode().split()
    git(repo, "update-index", "-z", "--index-info", data=b"".join(f"100644 {h}\t{path}\0".encode() for h, (path, _) in zip(hashes, entries)))


def start(dest, repo_url):
    """A clone of the tag with its commit checked and its tree in the index, nothing checked out."""
    subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "--quiet", "--no-checkout", "--depth", "1", "--branch", PIN["tag"], repo_url, str(dest)], check=True)
    head = git(dest, "rev-parse", "HEAD^{commit}").decode().strip()
    if head != PIN["commit"]:
        raise SystemExit(f"FAIL the tag {PIN['tag']} is commit {head}, not {PIN['commit']}")
    git(dest, "read-tree", "HEAD")


def build(a):
    dest = Path(a.dest).resolve()
    start(dest, a.repo or PIN["repo"])
    import_sources(dest, a.crates, a.component)
    git(dest, "apply", "--cached", "--binary", "--whitespace=nowarn", str(PATCH))
    tree = git(dest, "write-tree").decode().strip()
    if tree != PIN["tree"]:
        raise SystemExit(f"FAIL tree {tree}, expected {PIN['tree']}")
    for k, v in (("core.autocrlf", "false"), ("core.longpaths", "true")):
        git(dest, "config", k, v)
    git(dest, "checkout-index", "-a", "-f")
    print(f"PASS tree {tree}: identical to the lab's HEAD")


def export(a):
    """The patch between (tag + published sources) and the lab's HEAD."""
    work = Path(a.work).resolve()
    start(work, Path(a.t82).resolve().as_uri())
    git(work, "fetch", "--quiet", "--depth", "1", Path(a.t82).resolve().as_uri(), "HEAD")
    want = git(work, "rev-parse", "FETCH_HEAD^{tree}").decode().strip()
    import_sources(work, a.crates, a.component)
    base = git(work, "write-tree").decode().strip()
    PATCH.write_bytes(git(work, "diff-tree", "-r", "-p", "--binary", "--full-index", "--no-renames", base, want))
    print(f"patch {PATCH.stat().st_size} B; lab tree {want}; pinned {PIN['tree']}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="step", required=True)
    b = s.add_parser("build")
    b.add_argument("dest")
    e = s.add_parser("export")
    e.add_argument("t82")
    e.add_argument("work")
    for q in (b, e):
        q.add_argument("--crates")
        q.add_argument("--component")
        q.add_argument("--repo")
    a = p.parse_args()
    build(a) if a.step == "build" else export(a)


if __name__ == "__main__":
    main()
