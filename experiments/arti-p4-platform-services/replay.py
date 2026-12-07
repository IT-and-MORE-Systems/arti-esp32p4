"""Replay a complete matched COM8 capture without opening a serial port."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"arti-p4-state"))
from hardware import FILES, layout, require

def digest(data):
    return hashlib.sha256(data).hexdigest()

def validate(mode,image,raw):
    layout(image)
    require(raw.endswith(b"\n"),"truncated UART")
    require(not any(x in raw.lower() for x in [b"guru meditation", b"panicked at", b"abort() was called", b"stack canary", b"brownout"]), "unexpected panic")
    rom=b"ESP-ROM:esp32p4"
    require(raw.count(rom)==(2 if mode=="fault" else 1) and raw.count(b"rst:0x")==raw.count(rom),"reset count")
    rows=[]
    for line in raw.splitlines():
        if b"SG27 " in line:
            require(line.startswith(b"SG27 {") and line.count(b"SG27 ")==1,"malformed record")
            rows.append(json.loads(line[5:]))
    boot=rows[0]
    require(raw.index(rom)<raw.index(b'SG27 {"event":"boot"'),"boot order")
    require(boot["event"]=="boot" and boot["experiment"]=="049" and boot["revision"]==103 and
            boot["profile"]=="C" and boot["board"]=="waveshare-p4-poe" and boot["cores"]==2 and boot["tick_hz"]==100 and
            boot["cpu_hz"]==360000000 and boot["flash_bytes"]==boot["psram_bytes"]==32*1024*1024 and
            boot["elf_sha256"]==digest((image/"arti_runtime_probe.elf").read_bytes()),"boot identity")
    expected=["boot","entropy_init_us","entropy_ready","phase","getrandom02","first_fill_us","getrandom04",
              "native_getentropy","std_seed","rand08_seed","rand10_seed","arti_ed25519_seed"]
    if mode=="ordinary":
        expected+=["sqlite_rng","provider_denials","phase","clock_concurrency_checks","monotonic_us","phase","storage_calls","result"]
        require(b"Returned from app_main()" in raw[raw.index(b'SG27 {"event":"result"'):],"missing completion")
        require(b"SG48 " not in raw and rows[-1]=={"event":"result","status":"PASS","rc":0,"alloc_fail":0},"ordinary outcome")
    else:
        fatal=b"SG48 ENTROPY_FATAL"
        held=b"SG48 FATAL_BOOT_HELD"
        require([line.strip() for line in raw.splitlines() if b"SG48 " in line]==[fatal,held],"fatal records")
        require(b"SW_CPU_RESET" in raw[raw.rindex(rom):] and b"Returned from app_main()" in raw[raw.index(held):],"held reset")
        require(raw.count(fatal)==raw.count(held)==1 and
                raw.index(b'"arti_ed25519_seed"')<raw.index(fatal)<raw.rindex(rom)<raw.index(held) and
                b"SG27 " not in raw[raw.index(fatal):],"fault, reset and held boot sequence")
    require([r["event"] for r in rows]==expected,"event sequence")
    values={r["event"]:r["value"] for r in rows if "value" in r}
    for name in ["getrandom02","getrandom04","native_getentropy","std_seed","rand08_seed","rand10_seed","arti_ed25519_seed"]+(["sqlite_rng"] if mode=="ordinary" else []):
        require(type(values[name]) is int and values[name]>0,"unrouted consumer")
    require(values["entropy_ready"]==1 and values["entropy_init_us"]>0 and values["first_fill_us"]>=0,"startup")
    phases=[r for r in rows if r["event"]=="phase"]
    require([r["phase"] for r in phases]==([1,20,6] if mode=="ordinary" else [1]),"phase order")
    prev=-1
    for i,r in enumerate(phases,1):
        require(r["seq"]==i and r["cycle"]==0 and r["core"]==int(r["phase"]==20) and
                r["us"]>prev and r["tasks"]>0 and r["internal_stack"]==1 and r["stack_free_bytes"]>0 and
                r["other_fail"]==0,"phase")
        prev=r["us"]
        for key in ["internal","psram"]:
            free,low,largest,fails=r[key]
            require(0<low<=free and 0<largest<=free and fails==0,"heap bounds")
    if mode=="ordinary":
        require(values["storage_calls"]==0 and values["provider_denials"]==2 and values["clock_concurrency_checks"]==1 and
                70000<=values["monotonic_us"]<2000000,"ordinary measurements")
    return {"mode":mode,"outcome":"PASS" if mode=="ordinary" else "EXPECTED_ENTROPY_FATAL",
            "records":len(rows),"elf_sha256":boot["elf_sha256"],"app_sha256":digest((image/FILES["0x10000"]).read_bytes()),
            "uart_sha256":digest(raw),"measurements":values,"phases":phases}

def replay(mode,image,raw):
    verdict=validate(mode,image,raw)
    # Accepted capture identity also detects semantically plausible fabricated measurements.
    accepted=json.loads((HERE/"evidence/identities.json").read_text())[mode]
    require(all(verdict[k]==v for k,v in accepted.items()),"archive identity")
    return verdict

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["ordinary","fault"])
    parser.add_argument("image",type=Path)
    parser.add_argument("raw",type=Path)
    args=parser.parse_args()
    verdict=replay(args.mode,args.image,args.raw.read_bytes())
    print(json.dumps(verdict,indent=2))

if __name__=="__main__":
    main()
