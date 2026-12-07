"""Audit direct destinations in the actual RV32 final link (including relaxed jalr)."""
import argparse
import json
from pathlib import Path
import re
import subprocess

def audit(disassembly, mode):
    owner = ""
    symbols = set()
    edges = {}
    watched = {"esp_fill_random", "__wrap_esp_fill_random", "esp_random", "platform_entropy_fill",
               "platform_julian_ms", "bootloader_random_enable"}
    for line in disassembly.splitlines():
        label = re.match(r"^\s*[\da-f]+ <(.+)>:$", line)
        if label:
            owner = label[1]
            symbols.add(owner)
            continue
        target = re.search(r"<([^<>]+)>$", line)
        if target and target[1] in watched:
            edges.setdefault(target[1],set()).add(owner)
    if edges.get("esp_fill_random") != {"platform_source_read"}:
        raise ValueError("direct source bypass or missing hardware edge")
    if edges.get("esp_random") != {"esp_fill_random"}:
        raise ValueError("unrouted native random word")
    if edges.get("bootloader_random_enable") != {"platform_source_enable"}:
        raise ValueError("hardware initialization owner")
    if "__wrap_esp_fill_random" not in edges.get("platform_entropy_fill",set()):
        raise ValueError("wrapper bypass")
    if mode == "ordinary" and ("random_bytes" not in edges.get("platform_entropy_fill",set()) or "julian_ms" not in edges.get("platform_julian_ms",set())):
        raise ValueError("private SQLite callback routing")
    if "getrandom" not in edges.get("__wrap_esp_fill_random",set()):
        raise ValueError("native seed bypass")
    if ("platform_arm_stuck_source" in symbols) != (mode=="fault"):
        raise ValueError("fault mode")
    if symbols & {"state_mount","state_set","nvs_set_blob","sntp_init"}:
        raise ValueError("active storage or SNTP path")
    return {name:sorted(callers) for name,callers in sorted(edges.items())}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["ordinary","fault"])
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    asm = subprocess.check_output(["riscv32-esp-elf-objdump","-dC",args.elf],text=True,encoding="utf-8")
    print(json.dumps(audit(asm,args.mode), indent=2))

if __name__=="__main__":
    main()
