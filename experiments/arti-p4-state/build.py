"""Build the provisioner and ordinary reader from the same locked Rust archive."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from hardware import FILES, layout

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab",type=Path)
    args = parser.parse_args()
    lab = args.lab.resolve()
    subprocess.run([sys.executable,"-B",HERE/"prepare.py",lab,"--verify-only"],check=True)
    idf = Path(os.environ["IDF_PATH"])
    if subprocess.check_output(["git","rev-parse","HEAD"],cwd=idf,text=True).strip() != "051e4c4eb20346e043cdd47bc388fde75ff8af63":
        raise ValueError("unexpected ESP-IDF revision")
    driver = [sys.executable,idf/"tools/idf.py","-C",lab/"p4-image","-B",lab/"idf",
              "-D",f"SDKCONFIG={lab.as_posix()}/sdkconfig","-D","IDF_TARGET=esp32p4",
              "-D",f"PROBE_ARCHIVE={lab.as_posix()}/profile.a"]
    subprocess.run([*driver,"-D","STATE_PROVISION_IMAGE=ON","reconfigure"],check=True)
    config = (lab/"sdkconfig").read_text().splitlines()
    for setting in ["ESP_MAIN_TASK_STACK_SIZE=16384","ESP_SYSTEM_HW_STACK_GUARD=y",
                    "FREERTOS_CHECK_STACKOVERFLOW_CANARY=y","NVS_ALLOCATE_CACHE_IN_SPIRAM=y"]:
        if "CONFIG_"+setting not in config:
            raise ValueError(setting)
    subprocess.run([sys.executable,"-B",HERE.parent/"arti-p4-resources/build.py",lab,"C"],check=True)
    layout(lab/"matched/C")
    subprocess.run([*driver,"-D","STATE_PROVISION_IMAGE=OFF","build"],check=True)
    reader = lab/"matched/reader"
    for name in [*FILES.values(),"arti_runtime_probe.elf","arti_runtime_probe.map","flasher_args.json"]:
        dest = reader/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(lab/"idf"/name,dest)
    shutil.copyfile(lab/"sdkconfig",reader/"sdkconfig")
    layout(reader)
    print("Writer:",lab/"matched/C")
    print("Reader:",reader)


if __name__ == "__main__":
    main()
