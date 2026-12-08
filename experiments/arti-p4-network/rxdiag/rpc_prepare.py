"""Install the hash-checked #070 Hosted sources into an isolated prepared P4 lab."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
INCLUDE = 'include("${CMAKE_CURRENT_SOURCE_DIR}/main/rx70/overlay.cmake")'
CMAKE = """if(SG64_PROFILE MATCHES "^ps-(min|none)$")
    set(rxdir "${CMAKE_CURRENT_SOURCE_DIR}/main/rx70")
    rx64_replace(eh_host_core eh_host_core.c)
    foreach(unit eh_host_feat_rpc eh_host_feat_rpc_rx eh_host_feat_rpc_tx eh_host_feat_rpc_uid eh_host_feat_rpc_evt)
        rx64_replace(eh_host_feat_rpc "${unit}.c")
    endforeach()
endif()
"""

def prepare(lab):
    image = lab.resolve(strict=True) / "p4-image"
    main = image / "main"
    recipe = main / "rx64/profile.cmake"
    original = recipe.read_bytes()
    dest = main / "rx70"
    patch = HERE / "hosted-lifetime.patch"
    pins = json.loads((HERE / "rpc-pins.json").read_bytes())
    hosted = image / "managed_components/espressif__esp_hosted/host"
    with tempfile.TemporaryDirectory(dir=main) as work:
        source = Path(work)
        for name, digest in pins["input"].items():
            group = "eh_host_core" if name == "eh_host_core.c" else "features/eh_host_feat_rpc"
            raw = (hosted / group / "src" / name).read_bytes()
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"unmatched Hosted source {name}")
            (source/name).write_bytes(raw.replace(b"\r\n",b"\n"))
        subprocess.run(["git","-c","core.autocrlf=false","apply","--no-index","--unidiff-zero","--whitespace=nowarn",str(patch)],cwd=source,env=dict(os.environ,GIT_CEILING_DIRECTORIES=str(source.parent)),check=True)
        for name, digest in pins["output"].items():
            if sha256((source/name).read_bytes()).hexdigest() != digest:
                raise ValueError(f"unmatched corrected source {name}")
        (source/"overlay.cmake").write_bytes(CMAKE.encode())
        if dest.exists():
            if set(p.name for p in dest.iterdir()) != set(p.name for p in source.iterdir()) or any(
                    p.read_bytes() != (dest/p.name).read_bytes() for p in source.iterdir()):
                raise ValueError("unmatched existing RPC overlay")
        else:
            shutil.copytree(source,dest)
    if INCLUDE.encode() not in original:
        recipe.write_bytes(original.rstrip()+b"\n"+INCLUDE.encode()+b"\n")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab",type=Path)
    prepare(parser.parse_args().lab)
