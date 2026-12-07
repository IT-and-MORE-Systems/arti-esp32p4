"""Verify the imported snapshot, current build inputs and optional prepared Arti lab."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
META = Path(__file__).resolve().parent
REV = "1feb307b60d84e6e87d5477728d2465b785e2f42"


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepared_digest(lab):
    if git(lab, "rev-parse", "HEAD").decode().strip() != REV:
        raise ValueError("unexpected upstream revision")
    # Include every upstream file and every file in the overlay input directories.
    names = set(git(lab, "ls-files", "-z").decode().strip("\0").split("\0"))
    for directory in ("crates", "p4-deps", "p4-image", "p4-runtime-probe"):
        names.update(p.relative_to(lab).as_posix() for p in (lab / directory).rglob("*")
                     if p.is_file())
    entries = []
    for name in sorted(names):
        path = lab / name
        if path.is_dir():  # uninitialized upstream submodule, pinned by HEAD
            continue
        entries.append(name + "\0" + digest(path.read_bytes()) + "\n")
    return {"files": len(entries), "sha256": digest("".join(entries).encode())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    board_inputs = json.loads((META / "waveshare.json").read_text())
    parser.add_argument("--board", choices=["guition", *board_inputs["prepared"]], default="guition",
                        help="expected board layout of the prepared lab")
    parser.add_argument("--lab", type=Path)
    parser.add_argument("--sqlite-footprint", action="store_true",
                        help="verify the #030 overlay and exact waveshare-pre3 candidate tree")
    parser.add_argument("--source", type=Path, help="optional original SimpleGo Git checkout")
    args = parser.parse_args()
    if args.sqlite_footprint and (args.board != "waveshare-pre3" or not args.lab):
        parser.error("--sqlite-footprint requires --board waveshare-pre3 and --lab")
    manifest = json.loads((META / "transfer.json").read_text())
    for item in manifest["inputs"]:
        dest = item["destination_path"]
        snapshot = manifest["mapping"][item["source_commit"]]
        values = [git(ROOT, "show", snapshot + ":" + dest)]
        if args.source:
            values.append(git(args.source, "show", item["source_commit"] + ":" + item["source_path"]))
        if dest != "CONTRIBUTING.md" and Path(dest).name != "README.md" and dest not in board_inputs["files"]:
            values.append((ROOT / dest).read_bytes())
        if any(digest(data) != item["sha256"] for data in values):
            raise ValueError(dest)
    print(f'{len(manifest["inputs"])} transferred inputs verified')
    for name, expected in board_inputs["files"].items():
        if digest((ROOT / name).read_bytes()) != expected:
            raise ValueError(name)
    for item in json.loads((META / "upstream-notices.json").read_text()):
        path = ROOT / item["destination_path"]
        if digest(path.read_bytes()) != item["sha256"]:
            raise ValueError(path)
        if args.lab and digest(git(args.lab, "show", REV + ":" + item["source_path"])) != item["sha256"]:
            raise ValueError(item["source_path"])
    if args.lab:
        expected = (json.loads((META / "prepared.json").read_text()) if args.board == "guition"
                    else board_inputs["prepared"][args.board])
        if args.sqlite_footprint:
            trial = json.loads((META / "sqlite-footprint.json").read_text())
            if digest((ROOT / trial["overlay"]).read_bytes()) != trial["overlay_sha256"]:
                raise ValueError(trial["overlay"])
            expected = trial["prepared"]
        actual = prepared_digest(args.lab.resolve())
        if expected != actual:
            raise ValueError(f"prepared tree differs: {actual}")
        print(actual)


if __name__ == "__main__":
    main()
