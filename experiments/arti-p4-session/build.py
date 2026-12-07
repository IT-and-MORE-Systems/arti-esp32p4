"""Build matched migration and ordinary Waveshare images in the prepared lab."""
import argparse
from pathlib import Path
import os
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
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=idf, text=True).strip() != "051e4c4eb20346e043cdd47bc388fde75ff8af63":
        raise ValueError("ESP-IDF revision")
    target = "riscv32imafc-esp-espidf"
    build = lab / "idf"
    driver = [sys.executable, idf / "tools/idf.py", "-C", lab / "p4-image", "-B", build,
              "-D", f"SDKCONFIG={lab.as_posix()}/sdkconfig", "-D", "IDF_TARGET=esp32p4",
              "-D", f"PROBE_ARCHIVE={lab.as_posix()}/profile.a"]
    subprocess.run([*driver, "reconfigure"], check=True)
    config = (lab / "sdkconfig").read_text().splitlines()
    for setting in ["ESP_MAIN_TASK_STACK_SIZE=16384", "ESP_SYSTEM_HW_STACK_GUARD=y",
                    "FREERTOS_CHECK_STACKOVERFLOW_CANARY=y", "NVS_ALLOCATE_CACHE_IN_SPIRAM=y",
                    "SPIRAM_XIP_FROM_PSRAM=y", "ESP32P4_SELECTS_REV_LESS_V3=y"]:
        if "CONFIG_" + setting not in config:
            raise ValueError(f"Waveshare profile: {setting}")
    env = dict(os.environ, RUSTUP_TOOLCHAIN="nightly-2026-10-19", CARGO_NET_OFFLINE="true",
               CARGO_TARGET_RISCV32IMAFC_ESP_ESPIDF_RUSTFLAGS="--cfg espidf_time64 --cfg espidf_picolibc",
               CC_riscv32imafc_esp_espidf="riscv32-esp-elf-gcc", AR_riscv32imafc_esp_espidf="riscv32-esp-elf-ar",
               LIBSQLITE3_FLAGS="-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5",
               CFLAGS_riscv32imafc_esp_espidf=f"@{build.as_posix()}/toolchain/cflags -DESP_PLATFORM -D_GNU_SOURCE -I{build.as_posix()}/config -I{idf.as_posix()}/components/esp_libc/platform_include")
    cache = Path(env.setdefault("CARGO_TARGET_DIR", str(lab / "target")))
    subprocess.run(["cargo", "build", "--release", "--locked", "-p", "p4-runtime-probe", "--no-default-features",
                    "--features", "constructor", "--target", target, "-Zbuild-std=std,panic_abort"], cwd=lab, env=env, check=True)
    shutil.copyfile(cache / target / "release/libp4_runtime_probe.a", lab / "profile.a")
    for mode, flag in [("migrate", "ON"), ("ordinary", "OFF")]:
        subprocess.run([*driver, "-D", "STATE_PROVISION_IMAGE=" + flag, "build"], check=True)
        out = lab / "matched" / mode
        for name in [*FILES.values(), "arti_runtime_probe.elf", "arti_runtime_probe.map", "flasher_args.json"]:
            dest = out / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(build / name, dest)
        shutil.copyfile(lab / "sdkconfig", out / "sdkconfig")
        with (out / "sections.txt").open("w") as f:
            subprocess.run(["riscv32-esp-elf-size", "-A", out / "arti_runtime_probe.elf"], stdout=f, check=True)
        layout(out)


if __name__ == "__main__":
    main()
