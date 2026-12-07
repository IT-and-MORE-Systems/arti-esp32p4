"""Authorized COM8 factory-only transition with one loader connection per step."""
import argparse
import hashlib
from pathlib import Path
import re
import sys
import time
import esptool

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"arti-p4-state"))
from hardware import FILES, layout, require
from replay import validate
from elftools.elf.elffile import ELFFile

RECOVERY="ec5e2d40048357d567c6e5887bbbe83cf2ab3e785042bd4797e89260498b2140"
def sha(data):
    return hashlib.sha256(data).hexdigest()

def application(folder):
    layout(folder)
    return (folder/FILES["0x10000"]).read_bytes()

def mode_check(image, mode):
    with (image/"arti_runtime_probe.elf").open("rb") as f:
        symbols=ELFFile(f).get_section_by_name(".symtab")
        require(bool(symbols.get_symbol_by_name("platform_arm_stuck_source"))==(mode=="fault")
                and bool(symbols.get_symbol_by_name("platform_entropy_init")), "mode/owner")
    config=(image/"sdkconfig").read_text().splitlines()
    require("CONFIG_ESP_SYSTEM_PANIC_SILENT_REBOOT=y" in config, "fixed-only fatal output")

def capture(esp, path, mode):
    port=esp._port
    port.baudrate=115200
    port.timeout=0.25
    port.reset_input_buffer()
    esp.hard_reset()
    end=time.monotonic()+35
    tail=b""
    with path.open("xb",buffering=0) as out:
        while time.monotonic()<end:
            data=port.read(min(port.in_waiting or 1,16384))
            out.write(data)
            tail=(tail+data)[-4096:]
            if (b"FATAL_BOOT_HELD" if mode=="fault" else b'"event":"result"') in tail:
                end=min(end,time.monotonic()+1)
    return path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("step", choices=["fault","ordinary","verify"])
    p.add_argument("images",type=Path)
    p.add_argument("private",type=Path)
    p.add_argument("--recovery",type=Path,required=True)
    p.add_argument("--identity-log",type=Path,required=True)
    p.add_argument("--replace-probe",type=Path,help="matched previously installed, rejected probe for a retry")
    args=p.parse_args()
    images,out=args.images,args.private
    out.mkdir(exist_ok=True,parents=True)
    before=out/"private-before.bin"
    old=application(args.recovery)
    require(sha(old)==RECOVERY,"recovery image")
    images_by_mode={}
    for mode in ("fault","ordinary"):
        folder=images/mode
        images_by_mode[mode]=application(folder)
        mode_check(folder,mode)
    step=args.step
    if step=="fault" and not args.replace_probe:
        require(not before.exists(),"use a fresh private capture directory")
    else:
        require(before.stat().st_size==0x40000 and sha(before.read_bytes())==(out/"private-before.sha256").read_text().strip(),"private reference")
    expected={"fault":old,"ordinary":images_by_mode["fault"],"verify":images_by_mode["ordinary"]}[step]
    if args.replace_probe:
        with (args.replace_probe/"arti_runtime_probe.elf").open("rb") as f:
            sym=ELFFile(f).get_section_by_name(".symtab")
            previous_mode="fault" if sym.get_symbol_by_name("platform_arm_stuck_source") else "ordinary"
        mode_check(args.replace_probe,previous_mode)
        expected=application(args.replace_probe)
    table=(args.recovery/FILES["0x8000"]).read_bytes()
    require(all((images/m/FILES["0x8000"]).read_bytes()==table for m in images_by_mode),"incompatible tables")
    mac=re.search(r"(?mi)^MAC:\s*([0-9a-f:]+)",args.identity_log.read_text())
    require(mac is not None, "reference board identity")
    esp=esptool.detect_chip("COM8",115200)
    try:
        require(esp.get_chip_description()=="ESP32-P4 (revision v1.3)", "chip revision")
        require(bytes(esp.read_mac("BASE_MAC")).hex(":")==mac[1].lower(),"board identity")
        esp=esp.run_stub()
        esp.change_baud(921600)
        esptool.attach_flash(esp)
        require(esptool.detect_flash_size(esp)=="32MB","physical size")
        require(esp.read_flash(0x8000,len(table))==table,"installed partition table")
        require(esp.flash_md5sum(0x10000,len(expected))==hashlib.md5(expected).hexdigest(),"installed factory image")
        state=esp.read_flash(0x810000,0x40000)
        require(len(state)==0x40000, "state read")
        if step=="fault" and not args.replace_probe:
            before.write_bytes(state)
            (out/"private-before.sha256").write_text(sha(state)+"\n")
        else:
            require(state==before.read_bytes(),"persistent fixture changed")
            (out/("private-"+step+".sha256")).write_text(sha(state)+"\n")
        if step!="verify":
            new=images_by_mode[step]
            esptool.write_flash(esp,[(0x10000,new)],flash_mode="dio",flash_freq="40m",flash_size="32MB")
            require(esp.flash_md5sum(0x10000,len(new))==hashlib.md5(new).hexdigest(),"installed image readback")
        mode="fault" if step=="fault" else "ordinary"
        path=capture(esp,out/(step+".raw"),mode)
        result=validate(mode, images/mode, path.read_bytes())
        print(result["outcome"])
    finally:
        esp._port.close()
    print(f"PASS {step}: board, layout, application and private partition checks")

if __name__=="__main__":
    main()
