"""Bind two prepared builds, their linked observers, source tree and configuration."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile
from audit import audit
from resources import measure
from prepare import PINS

def sha(data):return hashlib.sha256(data).hexdigest()
def encoded(value):return (json.dumps(value,indent=2,sort_keys=True)+"\n").encode()
def git(root,*args):return subprocess.check_output(["git","-C",str(root),*args])
def inputs(lab):
    names=set(git(lab,"ls-files","-z").decode().rstrip("\0").split("\0"))
    for d in ("crates","p4-deps","p4-image","p4-network","p4-runtime-probe"):
        names.update(p.relative_to(lab).as_posix() for p in (lab/d).rglob("*") if p.is_file())
    return {n:sha((lab/n).read_bytes()) for n in sorted(names) if (lab/n).is_file()}

def pack(lab,idf,out,baseline):
    src=inputs(lab)
    meta=dict(prepared=dict(files=len(src),sha256=sha(encoded(src))),
        source_revisions=dict(arti=git(lab,"rev-parse","HEAD").decode().strip(),
        idf=git(idf,"rev-parse","HEAD").decode().strip(),
        lwip=git(idf/"components/lwip/lwip","rev-parse","HEAD").decode().strip()),
        upstream_source_hashes=PINS,
        generated={k:v for k,v in src.items() if k.startswith(("p4-image/main/rx64/","p4-network/src/"))
                   or k in ("Cargo.lock","p4-network/Cargo.toml","p4-image/dependencies.lock","p4-image/CMakeLists.txt",
                            "p4-image/main/network.c","p4-image/main/CMakeLists.txt","p4-image/sdkconfig.defaults")},
        historical_disabled={},profiles={})
    with zipfile.ZipFile(out/"sources.zip","w") as archive:
        for name,value in sorted(meta["generated"].items()):
            data=(lab/name).read_bytes()
            if sha(data)!=value:raise ValueError("prepared input changed")
            archive.writestr(zipfile.ZipInfo(name,(1980,1,1,0,0,0)),data,compress_type=zipfile.ZIP_DEFLATED)
    meta["generated_archive_sha256"]=sha((out/"sources.zip").read_bytes())
    for n in ("channel","held","linger"):
        elf=baseline/n/"arti_runtime_probe.elf"
        nm=subprocess.check_output(["riscv32-esp-elf-nm",elf])
        if b"rx64_" in nm:raise ValueError("observer in accepted image")
        meta["historical_disabled"][n]=sha(elf.read_bytes())
    with zipfile.ZipFile(out/"targets.zip","w",zipfile.ZIP_DEFLATED) as z:
        def add(name,data):
            info=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
            z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
        for profile in ("rx-c","rx-rust"):
            b=lab/("idf-"+profile)
            elf=b/"arti_runtime_probe.elf"
            proof=audit(profile,elf)
            cost=measure(b,idf)
            (out/(profile+"-costs.json")).write_bytes(encoded(cost))
            m=meta["profiles"][profile]=dict(linked=proof,resources_sha256=sha(encoded(cost)),files={})
            for name in ("arti_runtime_probe.bin","arti_runtime_probe.elf","sdkconfig","flasher_args.json",
                         "partition_table/partition-table.bin","bootloader/bootloader.bin"):
                data=((lab/("sdkconfig-"+profile)) if name=="sdkconfig" else b/name).read_bytes()
                m["files"][name]=sha(data)
                add(profile+"/"+name,data)
        for name in ("Cargo.lock","p4-image/dependencies.lock"):add(Path(name).name,(lab/name).read_bytes())
    meta["archive_sha256"]=sha((out/"targets.zip").read_bytes())
    with zipfile.ZipFile(out/"targets.zip") as z:
        for p,m in meta["profiles"].items():
            for n,h in m["files"].items():assert sha(z.read(p+"/"+n))==h
    (out/"artifacts.json").write_bytes(encoded(meta))
    print("Verified both matched profiles in targets.zip")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("lab","idf","output","accepted_profiles"):p.add_argument(n,type=Path)
    a=p.parse_args();pack(a.lab,a.idf,a.output,a.accepted_profiles)
