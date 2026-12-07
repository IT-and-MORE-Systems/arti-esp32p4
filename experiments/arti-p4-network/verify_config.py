"""Check resolved Kconfig and component lock before linking a network target."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent

def verify(config, lock):
    rows = set(config.read_text().splitlines())
    requested = (HERE / "sdkconfig.network").read_text().splitlines()
    requested += ["CONFIG_ESP_MAIN_TASK_STACK_SIZE=16384","CONFIG_ESP_SYSTEM_HW_STACK_GUARD=y",
                  "CONFIG_FREERTOS_CHECK_STACKOVERFLOW_CANARY=y","CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ_360=y",
                  "CONFIG_ESP_SYSTEM_PANIC_SILENT_REBOOT=y","CONFIG_LOG_MAXIMUM_LEVEL=0",
                  "CONFIG_ESP_HOSTED_HOST_SDIO_BUS_WIDTH=4","CONFIG_ESP_HOSTED_HOST_SDIO_SLOT=1",
                  "CONFIG_SPIRAM_XIP_FROM_PSRAM=y","CONFIG_SPIRAM_USE_CAPS_ALLOC=y","CONFIG_SPIRAM_SPEED_200M=y"]
    for row in requested:
        if not row or row.startswith("#"):
            continue
        if row.endswith("=n"):
            if row[:-2] + "=y" in rows:
                raise ValueError(f"disabled setting enabled: {row}")
        elif row not in rows:
            raise ValueError(f"configuration differs: {row}")
    if lock.read_text() != (HERE / "files/p4-image/dependencies.lock").read_text():
        raise ValueError("unrecognized IDF component lock")
    print("PASS resolved P4 configuration and IDF/Hosted lock")

if __name__ == "__main__":
    verify(*(Path(p) for p in sys.argv[1:]))
