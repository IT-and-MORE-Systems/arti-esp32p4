"""Board choices for the SG27 offline experiment, independent of the serial port."""
from dataclasses import dataclass


@dataclass(frozen=True)
class WaveshareRevision:
    min_revision: int
    max_revision: int
    cpu_mhz: int
    flash_mhz: int
    revision_defaults: str


# Distinct bootloaders/ROM layouts in IDF 6.1.1. Revisions use major*100+minor.
WAVESHARE = {
    "waveshare-pre3": WaveshareRevision(0, 199, 360, 40, "CONFIG_ESP32P4_SELECTS_REV_LESS_V3=y\nCONFIG_ESP32P4_REV_MIN_0=y"),
    "waveshare-v3": WaveshareRevision(300, 399, 400, 80, "CONFIG_ESP32P4_REV_MIN_300=y"),
}
BOARD_CHOICES = ("guition", *WAVESHARE)
WAVESHARE_BYTES = 32 * 1024 * 1024


def matches_board(name, boot):
    if name == "guition":
        return (boot.get("board") is None and boot["psram_bytes"] > 0
                and boot["cpu_hz"] == 400_000_000 and boot["revision"] >= 301)
    rev = WAVESHARE[name]
    return (boot.get("board") == "waveshare-p4-poe" and boot.get("base") == "38c058e"
            and rev.min_revision <= boot["revision"] <= rev.max_revision
            and boot["cpu_hz"] == rev.cpu_mhz * 1_000_000 and boot["psram_bytes"] == WAVESHARE_BYTES
            and boot.get("flash_bytes") == WAVESHARE_BYTES)
