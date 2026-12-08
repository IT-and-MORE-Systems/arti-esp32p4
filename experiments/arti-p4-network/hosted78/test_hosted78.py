"""#078 host test: the generated count and fix variants of the real Hosted
SDIO receive path against a simulated slave (seam/driver.c).

Usage: python -B test_hosted78.py HOSTED_COMPONENT SDKCONFIG_H [--records OUT.json]

HOSTED_COMPONENT is the lab's managed espressif__esp_hosted directory (its
inputs are hash-checked by generate.py). SDKCONFIG_H is the generated header of
the accepted channel configuration (checked against rxdiag/board_choice.py).
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "rxdiag"))
import generate  # noqa: E402
import board_choice  # noqa: E402

STUBS = ("esp_err.h", "endian.h", "esp_check.h", "esp_log.h", "esp_event.h", "esp_system.h")
INCLUDES = ("common/eh_common/include", "common/eh_frame/include", "common/eh_mempool/include",
            "common/eh_tlv/include", "host/eh_host_config/include", "host/eh_host_core/include",
            "host/mcu/eh_host_mcu_transport/include", "host/mcu/eh_host_mcu_transport/src",
            "port/os/include", "host/compat/include", "host/features/eh_host_feat_wifi/include",
            "host/features/eh_host_feat_rpc/include", "host/eh_host_autoinit/include")
SCENARIOS = ("missing-tlv-1609", "missing-tlv-single", "missing-tlv-oversize",
             "streaming-tlv-1609", "packet-tlv-1609")
BIG, SMALL, TAIL = 1494, 91, 88


def build(work, hosted, config, fixed):
    name = "fix" if fixed else "count"
    tree = work / name
    stub = work / "stub"
    tree.mkdir()
    for file, data in generate.variant(hosted, fixed).items():
        (tree / file).write_bytes(data)
    (tree / "h78.h").write_bytes(generate.lf((HERE / "h78.h").read_bytes()))
    flags = [os.environ.get("CC", "gcc"), "-std=gnu11", "-O1", "-g", "-w", "-I", str(tree), "-I", str(stub),
             "-I", str(HERE / "seam")] + [f"-I{hosted / d}" for d in INCLUDES]
    exe = work / f"driver-{name}.exe"
    subprocess.run(flags + [str(HERE / "seam/driver.c"), str(tree / "eh_host_mcu_transport_init_event.c"),
                            str(HERE / "seam/port.c"), "-o", str(exe)], check=True, timeout=120)
    return exe


def run(exe, scenario):
    out = subprocess.run([str(exe), scenario], capture_output=True, text=True, timeout=20)
    if out.returncode:
        raise AssertionError(f"{exe.name} {scenario}: exit {out.returncode}")
    return json.loads(out.stdout)


def check(count, fix):
    """The verdicts #078 asks for, plus controls."""
    c, f = count["missing-tlv-1609"], fix["missing-tlv-1609"]
    # Hypothesis 1: without the TLV the pinned host fixes a 1,536-byte target.
    assert (c["tlv_seen"], c["cp_mode"], c["target"]) == (0, 0, 1536), c
    # Hypothesis 2: the 1,609-byte read is skipped, the byte count never moves,
    # and every later read offers the same bytes plus the new ones: a stall.
    assert c["first_skip"] == 1609 and c["skipped"] == 3 and c["frames"] == [], c
    assert c["byte_count"] == 0 and c["read_bytes"] == 0 and c["largest"] == 1609 + 100 + 100, c
    # The corrected host keeps staging dynamic and delivers both frames, in order.
    assert (f["tlv_seen"], f["target"]) == (0, 0), f
    assert f["frames"] == [BIG, SMALL, TAIL, TAIL] and f["skipped"] == 0 and f["multi"] == 1, f
    assert f["byte_count"] == f["queued_bytes"] == f["read_bytes"] and f["wrong_bytes"] == 0, f
    # Control: single frames fit 1,536 bytes and pass in both variants.
    for r in (count["missing-tlv-single"], fix["missing-tlv-single"]):
        assert r["frames"] == [BIG, SMALL, TAIL] and r["skipped"] == 0 and r["wrong_bytes"] == 0, r
    # Control: a CP that reports streaming mode and its queue gets a large target.
    for r in (count["streaming-tlv-1609"], fix["streaming-tlv-1609"]):
        assert r["tlv_seen"] == 1 and r["target"] == 1536 * 20, r
        assert r["frames"] == [BIG, SMALL, TAIL, TAIL] and r["skipped"] == 0, r
    # A CP that reports packet mode keeps the 1,536 target. The pinned host
    # stalls on an aggregated read; the corrected host drains it and goes on.
    cp, fp = count["packet-tlv-1609"], fix["packet-tlv-1609"]
    assert cp["target"] == 1536 and cp["frames"] == [] and cp["skipped"] == 3, cp
    assert fp["target"] == 1536 and fp["discarded"] == 1 and fp["frames"] == [TAIL, TAIL], fp
    assert fp["byte_count"] == fp["queued_bytes"], fp
    # Above the 32 KiB bound the corrected host drains instead of growing.
    co, fo = count["missing-tlv-oversize"], fix["missing-tlv-oversize"]
    assert co["frames"] == [] and co["skipped"] == 3, co
    assert fo["discarded"] == 1 and fo["frames"] == [TAIL, TAIL] and fo["byte_count"] == fo["queued_bytes"], fo
    for r in (*count.values(), *fix.values()):
        assert r["read_fail"] == 0 and r["wrong_bytes"] == 0, r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hosted", type=Path)
    parser.add_argument("sdkconfig_h", type=Path)
    parser.add_argument("--records", type=Path)
    args = parser.parse_args()
    if sha256(args.sdkconfig_h.read_bytes()).hexdigest() != board_choice.HEADER_SHA256:
        raise SystemExit("unexpected sdkconfig.h")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        stub = work / "stub"
        stub.mkdir()
        for name in STUBS:
            (stub / name).write_text('#pragma once\n#include "seam.h"\n', encoding="ascii")
        (stub / "sdkconfig.h").write_bytes(args.sdkconfig_h.read_bytes())
        exes = {fixed: build(work, args.hosted, args.sdkconfig_h, fixed) for fixed in (False, True)}
        records = {("fix" if fixed else "count"): {s: run(exe, s) for s in SCENARIOS} for fixed, exe in exes.items()}
    check(records["count"], records["fix"])
    if args.records:
        args.records.write_text(json.dumps(records, indent=1) + "\n", encoding="ascii")
    for variant, rows in records.items():
        for s, r in rows.items():
            print(f"{variant:5} {s:22} target={r['target']:5} skipped={r['skipped']} first_skip={r['first_skip']} "
                  f"discarded={r['discarded']} frames={r['frames'] if len(r['frames']) < 6 else len(r['frames'])}")
    print("PASS #078 host test: pinned host stalls on a 1,609-byte read without the SDIO mode TLV; "
          "corrected host delivers both frames")


if __name__ == "__main__":
    main()
