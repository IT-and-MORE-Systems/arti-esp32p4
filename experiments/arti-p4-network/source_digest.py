"""Identify the pinned Arti checkout and all prepared source inputs."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

def source_tree(lab):
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=lab)
    paths = {lab / name for name in tracked.decode().strip("\0").split("\0")}
    for directory in ("crates", "p4-deps", "p4-image", "p4-runtime-probe", "p4-network"):
        for path in (lab / directory).rglob("*"):
            if path.is_file() and "managed_components" not in path.relative_to(lab).parts:
                paths.add(path)
    entries = []
    for path in sorted((p for p in paths if p.is_file()), key=lambda p:p.relative_to(lab).as_posix()):
        name = path.relative_to(lab).as_posix()
        data = path.read_bytes()
        entries.append(name + "\0" + hashlib.sha256(data).hexdigest() + "\n")
    return {"files":len(entries), "sha256":hashlib.sha256("".join(entries).encode()).hexdigest()}

if __name__ == "__main__":
    print(json.dumps(source_tree(Path(sys.argv[1]).resolve()), indent=2))
