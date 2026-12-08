"""Measure GCC stack frames with the actual target TU flags and extract linked costs (Windows build)."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

def measure(build,idf):
    cmds=json.loads((build/"compile_commands.json").read_bytes())
    lab=build.parent
    before={n:idf/"components/lwip/lwip/src/core"/n for n in ("tcp.c","tcp_in.c")}
    before["wlanif.c"]=idf/"components/esp_netif/lwip/netif/wlanif.c"
    before["eh_host_bus_sdio.c"]=next((lab/"p4-image/managed_components").rglob("eh_host_bus_sdio.c"))
    stacks={}
    bss={}
    defs={}
    with tempfile.TemporaryDirectory() as work:
        dst=Path(work)
        for row in cmds:
            path=Path(row["file"])
            if path.parent.name!="rx64":continue
            base=row["command"].rsplit(" -o ",1)[0]
            paths=[("observer",path)]
            if path.name in before:paths.append(("upstream",before[path.name]))
            for tag,source in paths:
                obj=dst/(tag+"-"+path.stem+".o")
                subprocess.run(base+f' -fstack-usage -o "{obj}" -c "{source}"',cwd=build,check=True,
                               stdout=subprocess.DEVNULL)
                values={}
                for line in obj.with_suffix(".su").read_text().splitlines():
                    location,size,bound=line.split("\t")
                    values[location.rsplit(":",1)[1]]=dict(bytes=int(size),bound=bound)
                stacks.setdefault(path.name,{})[tag]=values
            if path.name in ("rxdiag.c","tcp_in.c","echo.c"):
                nm=subprocess.check_output(["riscv32-esp-elf-nm","-S",build/row["output"]],text=True)
                for sym in nm.splitlines():
                    m=re.fullmatch(r"[a-f0-9]+ ([a-f0-9]+) [bBdD] (\w+)",sym)
                    if m and (path.name!="tcp_in.c" or m[2].startswith("rx64_")):
                        bss[path.name+"/"+m[2]]=int(m[1],16)
            if path.name=="tcp_in.c":
                macros=("CHECKSUM_CHECK_TCP","CHECKSUM_GEN_TCP","CHECKSUM_CHECK_IP","CHECKSUM_GEN_IP",
                        "CHECKSUM_CHECK_UDP","LWIP_CHECKSUM_CTRL_PER_NETIF","TCP_QUEUE_OOSEQ","LWIP_WND_SCALE")
                probe=dst/"effective.c"
                probe.write_text('#include "lwip/opt.h"\n'+"".join(
                    f"#if {k}\nRX64_MACRO {k.lower()} 1\n#else\nRX64_MACRO {k.lower()} 0\n#endif\n" for k in macros))
                out=subprocess.check_output(base+f' -E -P "{probe}"',cwd=build,text=True)
                defs={m[1].upper():int(m[2]) for m in re.finditer(r"^RX64_MACRO (\w+) ([01])$",out,re.M)}
                if len(defs)!=len(macros):raise ValueError("unresolved checksum configuration")
    return dict(static_storage_bytes=bss,object_static_total=sum(bss.values()),target_macros=defs,stack_frames=stacks)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("build","idf","output"):p.add_argument(n,type=Path)
    a=p.parse_args()
    a.output.write_text(json.dumps(measure(a.build,a.idf),indent=2,sort_keys=True)+"\n")
