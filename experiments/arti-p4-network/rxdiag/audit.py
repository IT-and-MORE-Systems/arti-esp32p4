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
    path="rx64_c_echo" if profile in ("rx-c","ps-min","ps-none") else "rx64_rust_echo"
    other="rx64_rust_echo" if profile in ("rx-c","ps-min","ps-none") else "rx64_c_echo"
    required={"rx64_bind","rx64_native","rx64_note","rx64_frame","rx64_tuple","rx64_arm","rx64_dump",
              path,"tcp_input","tcp_connect","wlanif_input","eh_host_wifi_get_ps"}
    forbidden={other,"network_stress","network_diagnostic","sg58_close","__wrap_sys_arch_sem_wait"}
    if profile in ("ps-min","ps-none"):
        required.update(("rx68_condition","rx68_compare","rx68_exchange_snapshot","eh_host_wifi_set_ps"))
        blocks = dict(re.findall(r"^[0-9a-f]+ <([^>]+)>:\n((?:[^\n]+\n)*)",asm,re.M))
        control = blocks.get("rx68_compare","")
        socket_path = blocks.get("socket_exchange","")
        if any(socket_path.count("<"+name+">") != 1 for name in ("lwip_connect","lwip_send","lwip_recv")):
            raise ValueError("unexpected C socket path")
        for wrapper in ("eh_host_wifi_get_ps","eh_host_wifi_set_ps"):
            if "<eh_host_feat_rpc_request_sync>" not in blocks.get(wrapper,""):
                raise ValueError("missing Hosted synchronous request: "+wrapper)
        required.update(("eh_host_feat_rpc_request_sync","socket_exchange"))
        expected = 1 if profile=="ps-min" else 0
        if not re.search(rf"\bli\s+a0,{expected}\s*$",blocks.get("rx68_condition",""),re.M):
            raise ValueError("linked condition mismatch")
        for callee in ("rx68_condition","rx64_arm","rx64_c_echo","rx64_dump"):
            if control.count("<"+callee+">") != 1:
                raise ValueError("unexpected control call count: "+callee)
        for callee,count in (("eh_host_wifi_get_ps",3),("eh_host_wifi_set_ps",2)):
            if control.count("<"+callee+">") != count:
                raise ValueError("unexpected RPC call count: "+callee)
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
