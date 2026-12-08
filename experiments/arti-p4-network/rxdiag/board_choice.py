"""Persist and check the accepted Hosted board choice of the power-save profiles.

ESP-Hosted declares the choice ESP_HOSTED_DEV_BOARD in two Kconfig.ext files
with different defaults: P4_DEV_BOARD_NONE in the coprocessor file and
P4_DEV_BOARD_FUNC_BOARD for an ESP32-P4 host with an ESP32-C6. With the pinned
IDF 6.1.1 tools (esp-idf-kconfig 3.14.0) the first reconfiguration of a fresh
lab resolves FUNC_BOARD and writes the accepted #055 sdkconfig byte for byte,
with the choice marked "# default:". A later reconfiguration that reads this
file back resolves P4_DEV_BOARD_NONE. The selection therefore depends on how
often a lab was reconfigured.

`seed` writes the accepted configuration with only the default marker of the
selected member removed. kconfgen then keeps FUNC_BOARD as a user value on
every reconfiguration and drops the default markers of all five choice members.
`check` runs after reconfiguration. The profile sdkconfig must be either the
accepted file or that file without exactly those five marker lines, and the
generated sdkconfig.h must equal the header that the accepted configuration
generates.
"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ACCEPTED = "channel/sdkconfig"
ACCEPTED_SHA256 = "67bc94a148ea5e4c51ddd867992474ebe790de3ae973493274d98567ef54ae47"
HEADER_SHA256 = "470c5b8d9a6d503d0f67cfd67a1cb803e7b6e657c12c8f4112ecd201101dfece"
MARKER = b"# default:"
MEMBERS = (b"# CONFIG_ESP_HOSTED_P4_DEV_BOARD_NONE is not set",
           b"CONFIG_ESP_HOSTED_P4_DEV_BOARD_FUNC_BOARD=y",
           b"# CONFIG_ESP32P4_EYE_C6_BOARD is not set",
           b"# CONFIG_ESP32P4_TAB5_C6_BOARD is not set",
           b"# CONFIG_ESP_HOSTED_P4_C6_CORE_BOARD is not set")
SELECTED = MEMBERS[1]
SELECTED_MACRO = b"#define CONFIG_ESP_HOSTED_P4_DEV_BOARD_FUNC_BOARD 1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def accepted():
    """The accepted #055 channel sdkconfig, checked against its manifest."""
    with zipfile.ZipFile(HERE.parent / "review-055/targets.zip") as archive:
        data = archive.read(ACCEPTED)
    pinned = json.loads((HERE.parent / "review-055/manifest.json").read_bytes())["members"][ACCEPTED]
    if not sha(data) == pinned == ACCEPTED_SHA256:
        raise ValueError("unexpected accepted sdkconfig")
    return data


def without_markers(data, members):
    """Remove the one default marker directly above each named choice member."""
    lines = data.splitlines(keepends=True)
    bare = [line.rstrip(b"\r\n") for line in lines]
    drop = set()
    for member in members:
        found = [i for i, line in enumerate(bare) if line == member]
        if len(found) != 1 or found[0] == 0 or bare[found[0] - 1] != MARKER:
            raise ValueError("unexpected board choice: " + member.decode())
        drop.add(found[0] - 1)
    return b"".join(line for i, line in enumerate(lines) if i not in drop)


def seeded(base):
    return without_markers(base, (SELECTED,))


def effective(base):
    return without_markers(base, MEMBERS)


def seed(path):
    """Persist the user-set board choice. A profile still holding the accepted
    default-resolved file is converted; any other existing content is refused."""
    base = accepted()
    if path.exists():
        current = path.read_bytes()
        if current in (seeded(base), effective(base)):
            return
        if current != base:
            raise ValueError("unmatched existing profile configuration")
    path.write_bytes(seeded(base))


def check_config(data):
    base = accepted()
    if data not in (base, effective(base)):
        raise ValueError("reconfigured sdkconfig differs from the accepted configuration")


def check_header(generated):
    if SELECTED_MACRO not in generated.splitlines() or sha(generated) != HEADER_SHA256:
        raise ValueError("generated sdkconfig.h differs from the accepted configuration")


def check(config, header):
    """Compare the reconfigured profile with the accepted intended configuration."""
    check_config(config.read_bytes())
    check_header(header.read_bytes())
    print("PASS accepted configuration with FUNC_BOARD and matching sdkconfig.h")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("seed").add_argument("sdkconfig", type=Path)
    c = sub.add_parser("check")
    c.add_argument("sdkconfig", type=Path)
    c.add_argument("header", type=Path)
    args = parser.parse_args()
    if args.action == "seed":
        seed(args.sdkconfig)
    else:
        check(args.sdkconfig, args.header)
