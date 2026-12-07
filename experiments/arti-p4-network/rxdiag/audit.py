"""Audit the linked diagnostic and expected call sites in the matched target ELF."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

def audit(profile,elf):
    asm=subprocess.check_output(["riscv32-esp-elf-objdump","-dC",elf],encoding="utf-8")
    entries={}
    callers={}
    owner=""
    for line in asm.splitlines():
        label=re.match(r"^([0-9a-f]+) <(.*)>:$",line)
        if label:
            owner=label[2];entries[owner]=label[1]
        elif "<rx64_" in line:
            hit=re.search(r"<(rx64_\w+)>$",line)
            if hit:callers.setdefault(hit[1],set()).add(owner)
    path="rx64_c_echo" if profile=="rx-c" else "rx64_rust_echo"
    other="rx64_rust_echo" if profile=="rx-c" else "rx64_c_echo"
    required={"rx64_bind","rx64_native","rx64_note","rx64_frame","rx64_tuple","rx64_arm","rx64_dump",
              path,"tcp_input","tcp_connect","wlanif_input","eh_host_wifi_get_ps"}
    forbidden={other,"network_stress","network_diagnostic","sg58_close","__wrap_sys_arch_sem_wait"}
    if required-entries.keys() or forbidden.intersection(entries):
        raise ValueError(f"linked profile mismatch {required-entries.keys()}")
    if not ("tcp_connect" in callers["rx64_bind"] and "wlanif_input" in callers["rx64_frame"]
            and "tcp_input" in callers["rx64_tuple"] and len(callers["rx64_frame"])>=3):
        raise ValueError("missing linked receive entry points")
    notes=callers["rx64_note"]
    if not {"tcp_receive","tcp_input","wlanif_input","sdio_process_rx_task","sdio_push_pkt_to_queue"}<=notes:
        raise ValueError("missing linked stage")
    if profile=="rx-rust" and not (any("poll_read" in n for n in notes)
            and any("Provider" in n for n in callers["rx64_native"])):
        raise ValueError("missing adapter observation")
    raw=elf.read_bytes()
    app=elf.with_suffix(".bin").read_bytes()
    if app[0xb0:0xd0]!=hashlib.sha256(raw).digest():raise ValueError("unmatched image")
    return dict(profile=profile,elf_sha256=hashlib.sha256(raw).hexdigest(),
        application_sha256=hashlib.sha256(app).hexdigest(),locations={k:entries[k] for k in sorted(required)},
        callers={k:sorted(v) for k,v in callers.items()})

if __name__=="__main__":
    print(json.dumps(audit(sys.argv[1],Path(sys.argv[2])),indent=2))
