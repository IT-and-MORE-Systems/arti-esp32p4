"""Build the one-time COM8 initializer and the ordinary open-existing image."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-state"))
from hardware import FILES, layout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    args = parser.parse_args()
    lab = args.lab.resolve()
    subprocess.run([sys.executable, "-B", HERE / "prepare.py", lab, "--verify-only"], check=True)
    idf = Path(os.environ["IDF_PATH"])
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=idf, text=True).strip()
    if rev != "051e4c4eb20346e043cdd47bc388fde75ff8af63":
        raise ValueError("unexpected ESP-IDF revision")
    driver = [sys.executable, idf / "tools/idf.py", "-C", lab / "p4-image", "-B", lab / "idf",
              "-D", f"SDKCONFIG={lab.as_posix()}/sdkconfig", "-D", "IDF_TARGET=esp32p4",
              "-D", f"PROBE_ARCHIVE={lab.as_posix()}/profile.a"]
    subprocess.run([*driver, "-D", "STATE_PROVISION_IMAGE=ON", "reconfigure"], check=True)
    config = (lab / "sdkconfig").read_text().splitlines()
    for setting in ["ESP_MAIN_TASK_STACK_SIZE=16384", "ESP_SYSTEM_HW_STACK_GUARD=y",
                    "FREERTOS_CHECK_STACKOVERFLOW_CANARY=y", "NVS_ALLOCATE_CACHE_IN_SPIRAM=y",
                    "SPIRAM_XIP_FROM_PSRAM=y", "ESP32P4_SELECTS_REV_LESS_V3=y"]:
        if "CONFIG_" + setting not in config:
            raise ValueError(setting)
    subprocess.run([sys.executable, "-B", HERE.parent / "arti-p4-resources/build.py", lab, "C"], check=True)
    layout(lab / "matched/C")
    subprocess.run([*driver, "-D", "STATE_PROVISION_IMAGE=OFF", "build"], check=True)
    ordinary = lab / "matched/ordinary"
    for name in [*FILES.values(), "arti_runtime_probe.elf", "arti_runtime_probe.map", "flasher_args.json"]:
        dest = ordinary / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(lab / "idf" / name, dest)
    shutil.copyfile(lab / "sdkconfig", ordinary / "sdkconfig")
    with (ordinary / "sections.txt").open("w") as out:
        subprocess.run(["riscv32-esp-elf-size", "-A", ordinary / "arti_runtime_probe.elf"], stdout=out, check=True)
    layout(ordinary)


if __name__ == "__main__":
    main()
