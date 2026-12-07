"""Check the exact diagnostic event sequence against the matched ELF/application."""
import json
import re
import hashlib
from pathlib import Path
import argparse

def digest(data):
    return hashlib.sha256(data).hexdigest()

def validate(folder, capture, case):
    elf = digest((folder / "arti_runtime_probe.elf").read_bytes())
    app = (folder / "arti_runtime_probe.bin").read_bytes()
    if app[0xb0:0xd0] != bytes.fromhex(elf):
        raise ValueError("app/ELF mismatch")
    rows = []
    for line in capture.splitlines():
        if line.startswith(b"SG52 STACK "):
            if not re.fullmatch(rb"SG52 STACK (1|2|6) [a-f0-9]{8} [0-9]{1,7}", line):
                raise ValueError("stack sample")
            continue
        if line in (b"SG52 INPUT", b"SG48 ENTROPY_FATAL", b"SG48 FATAL_BOOT_HELD"):
            rows.append({"event":line.decode().split()[1]})
        else:
            rows.append(json.loads(line.removeprefix(b"SG27 ")))
    if not rows or rows.pop(0) != dict(boot_elf=elf, revision=103, flash_bytes=33554432, psram_bytes=33554432, cpu_hz=360000000):
        raise ValueError("boot mismatch")
    phases = [r for r in rows if r.get("event") == "phase"]
    if not phases or phases[0]["phase"] != 1 or any(r["seq"] != i+1 for i,r in enumerate(phases)):
        raise ValueError("resource phases")
    data = [(r["event"],r.get("value")) for r in rows if r["event"] not in
            {"phase","resource_phase","dma_free","dma_largest","dma_min"}]
    def take(name, value=None, positive=False):
        if not data or data[0][0] != name:
            raise ValueError(f"missing or misplaced {name}")
        actual = data.pop(0)[1]
        if value is not None and actual != value or positive and (type(actual) is not int or actual <= 0):
            raise ValueError(f"invalid {name}")
        return actual

    take("entropy_init_us",positive=True)
    take("entropy_ready",1)
    take("resolver_rejected",2)
    for name in "cp_boot_version cp_chip cp_rpc_tag cp_transfer_size cp_version_rc cp_major cp_minor cp_patch cp_caps cp_ext_caps".split():
        take(name,13 if name == "cp_chip" else None)
    take("ram_storage_rc",0)
    take("ram_storage_ack",1)
    take("INPUT")
    take("station_ip_us",positive=True)

    expected_timeout = case in ("pending-loss-timeout", "channel-loss-timeout")
    loss_case = case.removesuffix("-timeout")

    def negotiate():
        take("tcp_us",positive=True)
        take("tls_rng_calls",positive=True)
        take("tls_us",positive=True)
        if take("tls_version") not in (771,772):
            raise ValueError("TLS protocol")
        take("cipher",positive=True)
        take("group",positive=True)
        take("tls_certificate",1)
    def verified():
        for i in [1,2,3]:
            take("link_progress",i)
        take("certs_verified",1)
        if take("link_version") not in (4,5):
            raise ValueError("link version")
        take("CHANNEL_AUTHENTICATED",positive=True)
    def retire():
        if data and data[0][0] == "rx_peak_bytes":
            if not all(0 <= take(name) <= 4096 for name in ("rx_peak_bytes", "tx_peak_bytes")):
                raise ValueError("socket queue bound")
        take("heartbeat_max_us",positive=True)
        take("retire_us")
        take("owned_workers",0)
    if case == "cold":
        take("cold_denied",1)
    elif case == "underlay":
        take("tcp_us",positive=True)
        retire()
    else:
        if case == "fault":
            take("tcp_us",positive=True)
            take("tls_rng_calls",positive=True)
            take("tls_us",positive=True)
            for name in ("tls_version","cipher","group"): take(name,positive=True)
            take("post_kx_fault_armed",1)
            take("ENTROPY_FATAL")
            take("FATAL_BOOT_HELD")
        else:
            negotiate()
            if case == "identity":
                for i in [1,2,3]: take("link_progress",i)
                take("identity_rejected",1)
            elif loss_case == "pending-loss":
                take("pending_loss_requested",1)
                if data and data[0][0] == "link_progress": take("link_progress",1)
            else:
                verified()
                if loss_case == "channel-loss": take("channel_loss_requested",1)
            retire()
            if loss_case in ("pending-loss","channel-loss"):
                if take("loss_result") not in (30,39,42,45):
                    raise ValueError("unexpected loss outcome")
                bits = take("loss_bits")
                if bits & 10 != 10 or bits & 20:
                    raise ValueError("station loss confirmation")
                if not 0 <= take("loss_call_to_return_us") <= 500000:
                    raise ValueError("station loss latency")
                take("loss_event_to_return_us")
                take("station_loss_observed",1)
                take("station_reconnected",1)
                negotiate()
                if expected_timeout:
                    take("link_progress", 1)
                else:
                    verified()
                retire()
    if case != "fault":
        if phases[-1]["phase"] != 6 or not any(r["phase"] == 2 for r in phases):
            raise ValueError("missing station/shutdown sample")
        take("storage_calls",0)
        take("result")
        if rows[-1] != dict(event="result",status="FAIL" if expected_timeout else "PASS",
                            rc=33 if expected_timeout else 0,alloc_fail=0):
            raise ValueError("terminal failure")
    if data:
        raise ValueError("unexpected trailing event")
    return dict(case=case, outcome=("reconnect-link-timeout" if expected_timeout else
                                   "expected-fatal-stop" if case == "fault" else "pass"),
                elf_sha256=elf, application_sha256=digest(app), uart_sha256=digest(capture), wire="pending")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("uart", type=Path)
    p.add_argument("case", choices=["cold","underlay","positive","identity","fault","pending-loss","channel-loss","pending-loss-timeout","channel-loss-timeout"])
    a = p.parse_args()
    print(json.dumps(validate(a.folder, a.uart.read_bytes(), a.case), indent=2))
