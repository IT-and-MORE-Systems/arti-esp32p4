"""Independently verify or package the two lab-only images with their matched layout."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

from audit import audit
from source_digest import source_tree
from verify_config import verify

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "local-targets.zip"
MANIFEST = HERE / "local-artifacts.json"
FILES = ("arti_runtime_probe.bin","arti_runtime_probe.elf","sdkconfig")
LAYOUT = ("flasher_args.json","bootloader/bootloader.bin","partition_table/partition-table.bin")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def pack(lab):
    manifest = dict(base="4ed05b68eef2dd3596d11d135b1c55d28803f656", prepared=source_tree(lab),
                    idf="051e4c4eb20346e043cdd47bc388fde75ff8af63", lwip="c6f2f878e7b0f86033214b85547d579be43351e3",
                    profiles={}, members={})
    if MANIFEST.parent.name == "review-060":
        manifest.update(assignment="060",reviewed_head="567cc264fad84658fc25bc249d0cef6bee75025b")
    with zipfile.ZipFile(ARCHIVE,"x",compression=zipfile.ZIP_DEFLATED) as archive:
        def add(key, data):
            manifest["members"][key] = sha(data)
            archive.writestr(key,data)
        for profile in ("held","linger"):
            build = lab / ("idf-" + profile)
            cache = (build/"CMakeCache.txt").read_text()
            if "SG58_PROFILE:UNINITIALIZED="+profile not in cache and "SG58_PROFILE:STRING="+profile not in cache:
                raise ValueError("unmatched CMake profile")
            info = dict(cmake_profile=profile,cargo_features=[profile],files={})
            for name in FILES + LAYOUT:
                source = lab/("sdkconfig-"+profile) if name == "sdkconfig" else build/name
                data = source.read_bytes()
                add(profile+"/"+name,data)
                if name in FILES:
                    info["files"][name] = sha(data)
            result = audit(build/FILES[1],profile)
            add(profile+"/routing.json",(json.dumps(result,sort_keys=True,indent=2)+"\n").encode())
            manifest["profiles"][profile] = info
        add("Cargo.lock",(lab/"Cargo.lock").read_bytes())
        add("dependencies.lock",(lab/"p4-image/dependencies.lock").read_bytes())
    manifest["archive_sha256"] = sha(ARCHIVE.read_bytes())
    MANIFEST.write_bytes((json.dumps(manifest,indent=2,sort_keys=True)+"\n").encode())

def check():
    m = json.loads(MANIFEST.read_bytes())
    if sha(ARCHIVE.read_bytes()) != m["archive_sha256"]:
        raise ValueError("unmatched stress archive")
    with zipfile.ZipFile(ARCHIVE) as archive, tempfile.TemporaryDirectory() as work:
        if sorted(archive.namelist()) != sorted(m["members"]):
            raise ValueError("unmatched stress members")
        for name,digest in m["members"].items():
            if sha(archive.read(name)) != digest:
                raise ValueError("unmatched stress artifact")
        deps = Path(work)/"dependencies.lock"
        deps.write_bytes(archive.read("dependencies.lock"))
        for profile,info in m["profiles"].items():
            files = {f:m["members"][profile+"/"+f] for f in FILES}
            prefix = profile + "/"
            app = archive.read(prefix+FILES[0])
            route = json.loads(archive.read(prefix+"routing.json"))
            if (info["files"] != files or info["cargo_features"] != [profile] or info["cmake_profile"] != profile
                    or route["profile"] != profile or app[0xb0:0xd0].hex() != route["elf_sha256"]
                    or route["elf_sha256"] != files[FILES[1]]):
                raise ValueError("unmatched stress profile")
            cfg = Path(work)/profile
            cfg.write_bytes(archive.read(prefix+"sdkconfig"))
            verify(cfg,deps)
            print(profile,len(app),files[FILES[0]],files[FILES[1]])

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pack",type=Path)
    p.add_argument("--candidate-060", action="store_true")
    args = p.parse_args()
    if args.candidate_060:
        ARCHIVE = HERE / "review-060/targets.zip"
        MANIFEST = HERE / "review-060/artifacts.json"
    if args.pack:
        pack(args.pack)
    check()
