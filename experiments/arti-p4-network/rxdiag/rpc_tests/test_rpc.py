"""Compile the corrected Hosted TUs against a deterministic host port, then run
identical contrast schedules against the pinned and the corrected sources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
PORT_HEADERS = ("sdkconfig.h", "esp_log.h", "esp_timer.h", "eh_host_port.h",
                "eh_common_header_v2.h", "eh_common_interface.h")
CORE_HEADERS = ("eh_host_port_master_config.h", "eh_host_core.h", "eh_host_core_internal.h",
                "eh_host_transport_config.h", "eh_host_feat_system.h", "eh_host_auto_init.h",
                "esp_event.h", "eh_host_event.h", "eh_host_port_sync.h", "eh_host_port_task.h",
                "eh_host_feat_rpc_ext_v2.h", "eh_host_mcu_vserial.h")
SOURCES = ("eh_host_core.c", "eh_host_feat_rpc.c", "eh_host_feat_rpc_tx.c", "eh_host_feat_rpc_uid.c")

CONTRAST_SOURCES = ("eh_host_feat_rpc.c", "eh_host_feat_rpc_tx.c", "eh_host_feat_rpc_uid.c")
CALLER_DEADLINE_MS = 17


def headers(temp):
    for header in PORT_HEADERS:
        (temp/header).write_text('#include "seam_port.h"\n',encoding="ascii")
    for header in CORE_HEADERS:
        (temp/header).write_text('#include "core_port.h"\n',encoding="ascii")


def compile_flags(temp, first, original):
    return [os.environ.get("CC","gcc"), "-std=c11", "-O1", "-g", "-Wall", "-Wextra",
            "-Werror=implicit-function-declaration", "-Wno-unused-parameter", "-Wno-unused-function", "-Wno-unused-variable",
            "-I",str(temp), "-I",str(HERE), "-I",str(first), "-I",str(original/"include"), "-I",str(original/"src")]


def contrast(temp, tree, original, label):
    """Build contrast.c against one source tree and return its scenario records."""
    exe = temp/f"contrast-{label}.exe"
    subprocess.run(compile_flags(temp, tree, original)+[str(tree/name) for name in CONTRAST_SOURCES]
                   +[str(HERE/"contrast.c"),str(HERE/"dispatch.c"),"-o",str(exe)],check=True,timeout=60)
    out = subprocess.run([exe],check=True,timeout=10,capture_output=True,text=True).stdout
    return {row["scenario"]:row for row in map(json.loads,out.splitlines())}


def violations(row):
    return {k:v for key in row if isinstance(row[key],dict) and "violations" in row[key]
            for k,v in row[key]["violations"].items()}


def check(pinned, fixed):
    """Assert the ownership verdicts recorded in Engineering Communication #071."""
    # The pinned sources violate R1 on both timeout paths.
    assert pinned["timeout_while_queued"]["at_caller_return"]["violations"] == {"release_while_queued":1}
    assert pinned["timeout_while_queued"]["after_worker_settled"]["violations"] == {"serializer_access_after_release":1}
    assert pinned["timeout_overlapping_serialization"]["at_caller_return"]["violations"] == {"release_while_serializing":1}
    assert pinned["timeout_overlapping_serialization"]["after_worker_settled"]["violations"] == {"serializer_access_after_release":1}
    # R2: the responder signals a retired semaphore and parks an unowned reply.
    race = pinned["response_races_timeout"]
    assert race["rc"] == -1 and not race["response_delivered"] and race["caller_virtual_ms"] == CALLER_DEADLINE_MS
    assert race["at_caller_return"]["responses_parked"] == 1  # Reply in flight, no owner decided.
    assert race["after_worker_settled"]["violations"] == {"signal_retired_semaphore":1}
    # The seam refuses that signal with an error. RX then frees the reply that
    # remains parked, and deinit releases the same reply a second time.
    assert pinned["teardown"]["after_deinit"]["violations"] == {"double_release":1}
    # A duplicate reply stays parked without an owner until deinit.
    assert pinned["duplicate_response"]["rc"] == 0
    assert pinned["duplicate_response"]["after_worker_settled"]["responses_parked"] == 1
    assert pinned["teardown"]["after_deinit"]["responses_parked"] == 0
    # Every pinned completion signals outside the lock that retires its waiter.
    assert pinned["slot_reuse"]["after_calls"]["violations"] == {"signal_outside_retirement_lock":pinned["slot_reuse"]["calls"]}
    # The corrected sources record no violation in any phase.
    for name,row in fixed.items():
        assert violations(row) == {}, (name, row)
    for name in ("timeout_while_queued","timeout_overlapping_serialization","response_races_timeout",
                 "late_response_after_caller_completion","duplicate_response","serialization_failure",
                 "queue_rejection"):
        row = fixed[name]
        assert row["caller_virtual_ms"] <= CALLER_DEADLINE_MS, row
        settled = row["after_worker_settled"]
        assert (settled["requests_unreleased"],settled["requests_referenced"],settled["responses_parked"],
                settled["semaphores_live"]) == (0,0,0,0), row
    for name in ("timeout_while_queued","timeout_overlapping_serialization"):
        caller = fixed[name]["at_caller_return"]
        assert fixed[name]["rc"] == -1 and caller["requests_unreleased"] == caller["requests_referenced"] == 1
    race = fixed["response_races_timeout"]
    assert race["rc"] == 0 and race["response_delivered"] and race["caller_virtual_ms"] == CALLER_DEADLINE_MS
    assert fixed["duplicate_response"]["rc"] == 0
    assert fixed["late_response_after_caller_completion"]["rc"] == -1
    assert fixed["serialization_failure"]["rc"] == -1 and fixed["serialization_failure"]["caller_virtual_ms"] == 0
    assert fixed["queue_rejection"]["rc"] == -1 and fixed["queue_rejection"]["caller_virtual_ms"] == 0
    # slot_reuse runs 17 sequential calls that reuse a freed slot. It never
    # occupies all 16 synchronous slots at once.
    reuse = fixed["slot_reuse"]
    assert reuse["completed"] == reuse["calls"] and reuse["max_caller_virtual_ms"] == 0
    final = fixed["teardown"]
    assert final["stop_rc"] == final["deinit_rc"] == 0
    assert all(final["after_deinit"][k] == 0 for k in
               ("requests_unreleased","requests_referenced","responses_parked","semaphores_live"))


def main(lab, record=None):
    fixed = lab/"p4-image/main/rx70"
    original = lab/"p4-image/managed_components/espressif__esp_hosted/host/features/eh_host_feat_rpc"
    pins = json.loads((HERE.parent/"rpc-pins.json").read_bytes())
    for name in (*SOURCES, "eh_host_feat_rpc_rx.c", "eh_host_feat_rpc_priv.h"):
        if hashlib.sha256((fixed/name).read_bytes()).hexdigest() != pins["output"][name]:
            raise ValueError(f"unmatched corrected Hosted source for {name}")
    for name in (*CONTRAST_SOURCES, "eh_host_feat_rpc_rx.c", "eh_host_feat_rpc_priv.h"):
        if hashlib.sha256((original/"src"/name).read_bytes()).hexdigest() != pins["input"][name]:
            raise ValueError(f"unmatched pinned Hosted source for {name}")
    with tempfile.TemporaryDirectory() as work:
        temp = Path(work)
        headers(temp)
        exe = temp/"lifetime.exe"
        subprocess.run(compile_flags(temp, fixed, original)+[str(fixed/name) for name in SOURCES]
                       +[str(HERE/"lifetime.c"),str(HERE/"dispatch.c"),"-o",str(exe)],check=True,timeout=60)
        subprocess.run([exe],check=True,timeout=10)
        pinned = contrast(temp, original/"src", original, "pinned")
        corrected = contrast(temp, fixed, original, "corrected")
    if record:
        record.write_text(json.dumps(dict(pinned=pinned,corrected=corrected,
                                          pinned_input_sha256=pins["input"],corrected_sha256=pins["output"]),
                                     indent=2,sort_keys=True)+"\n",encoding="utf-8")
    check(pinned, corrected)
    print("contrast: pinned sources violate R1/R2; corrected sources record no violation")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab",type=Path)
    parser.add_argument("--record",type=Path,help="write the contrast records as JSON")
    args=parser.parse_args()
    main(args.lab.resolve(),args.record)
