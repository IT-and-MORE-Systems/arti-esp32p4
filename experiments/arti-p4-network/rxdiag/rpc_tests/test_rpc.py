"""Compile the three isolated corrected Hosted TUs against a deterministic host port."""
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

def main(lab):
    fixed = lab/"p4-image/main/rx70"
    original = lab/"p4-image/managed_components/espressif__esp_hosted/host/features/eh_host_feat_rpc"
    # This harness operates on the isolated correction. The negative controls
    # are metadata predicates in lifetime.c, independent of upstream execution.
    pins = json.loads((HERE.parent/"rpc-pins.json").read_bytes())["output"]
    for name in (*SOURCES, "eh_host_feat_rpc_rx.c", "eh_host_feat_rpc_priv.h"):
        if hashlib.sha256((fixed/name).read_bytes()).hexdigest() != pins[name]:
            raise ValueError(f"unmatched corrected Hosted source for {name}")
    with tempfile.TemporaryDirectory() as work:
        temp = Path(work)
        for header in PORT_HEADERS:
            (temp/header).write_text('#include "seam_port.h"\n',encoding="ascii")
        for header in CORE_HEADERS:
            (temp/header).write_text('#include "core_port.h"\n',encoding="ascii")
        exe = temp/"lifetime.exe"
        flags = [os.environ.get("CC","gcc"), "-std=c11", "-O1", "-g", "-Wall", "-Wextra",
                 "-Werror=implicit-function-declaration", "-Wno-unused-parameter",
                 "-I",str(temp), "-I",str(HERE), "-I",str(fixed), "-I",str(original/"include"), "-I",str(original/"src")]
        subprocess.run(flags+[str(fixed/name) for name in SOURCES]+[str(HERE/"lifetime.c"),str(HERE/"dispatch.c"),"-o",str(exe)],
                       check=True,timeout=60)
        subprocess.run([exe],check=True,timeout=10)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab",type=Path)
    main(parser.parse_args().lab.resolve())
