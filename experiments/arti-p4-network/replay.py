"""Check the exact diagnostic event sequence against the matched ELF/application."""
import json
import re
import hashlib
from pathlib import Path
import argparse

CASES = ("held", "linger", "cold", "underlay", "positive", "identity", "fault", "pending-loss", "channel-loss",
         "pending-loss-timeout", "channel-loss-timeout", "early-tls-deadline", "early-tcp-error",
         "early-pending-error", "early-link-deadline")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate UART field")
    return row

def validate(folder, capture, case):
    if case not in CASES:
        raise ValueError("unrecognized diagnostic case")
    elf = digest((folder / "arti_runtime_probe.elf").read_bytes())
    app = (folder / "arti_runtime_probe.bin").read_bytes()
    if app[0xb0:0xd0] != bytes.fromhex(elf):
        raise ValueError("app/ELF mismatch")
    # This format string is linked only in the instrumented resource sampler.
    # Select the schema from the matched application, independently of UART input.
    traced = b"SG52 STACK %u %08lx %lu\n\0" in app
    rows = []
    for line in capture.splitlines():
        if line.startswith(b"SG52 STACK "):
            match = re.fullmatch(rb"SG52 STACK (1|2|6) ([a-f0-9]{8}) ([0-9]{1,7})", line)
            if not match:
                raise ValueError("stack sample")
            rows.append(dict(event="STACK", phase=int(match[1]), task=match[2], reserve=int(match[3])))
        elif line in (b"SG52 INPUT", b"SG48 ENTROPY_FATAL", b"SG48 FATAL_BOOT_HELD"):
            rows.append({"event":line.decode().split()[1]})
        else:
            row = json.loads(line.removeprefix(b"SG27 "), object_pairs_hook=unique_fields)
            if not isinstance(row, dict) or ("event" in row and not isinstance(row["event"], str)):
                raise ValueError("invalid UART record")
            if row.get("event") in {"STACK","INPUT","ENTROPY_FATAL","FATAL_BOOT_HELD"}:
                raise ValueError("invalid UART record")
            rows.append(row)
    boot = rows.pop(0) if rows else {}
    if (boot != dict(boot_elf=elf, revision=103, flash_bytes=33554432, psram_bytes=33554432, cpu_hz=360000000)
            or any(type(boot[k]) is not int for k in ("revision","flash_bytes","psram_bytes","cpu_hz"))):
        raise ValueError("boot mismatch")

    def record(name):
        if not rows or rows[0].get("event") != name:
            raise ValueError(f"missing or misplaced {name}")
        return rows.pop(0)

    def integer(value, low=0, high=2**63-1):
        if type(value) is not int or not low <= value <= high:
            raise ValueError("invalid integer measurement")
        return value

    def take(name, value=None, positive=False, low=0, high=2**63-1):
        r = record(name)
        if set(r) != {"event", "value"}:
            raise ValueError(f"missing or unexpected {name} field")
        actual = integer(r["value"], 1 if positive else low, high)
        if value is not None and actual != value:
            raise ValueError(f"invalid {name}")
        return actual

    def marker(name):
        if record(name) != {"event": name}:
            raise ValueError(f"invalid {name} marker")

    seq = last_us = 0
    minima = {}
    internal_limit = 768 * 1024
    def phase(number):
        nonlocal seq, last_us
        r = record("phase")
        fields = {"event","seq","phase","cycle","us","core","stack_free_bytes","internal_stack",
                  "tasks","other_fail","psram","internal"}
        if set(r) != fields:
            raise ValueError("phase fields")
        seq += 1
        for key, expected in (("seq",seq),("phase",number),("cycle",0),("core",int(number == 5)),
                              ("internal_stack",1),("other_fail",0)):
            integer(r[key], expected, expected)
        last_us = integer(r["us"], last_us + 1)
        integer(r["stack_free_bytes"], 1, (64 if number == 5 else 16) * 1024)
        tasks = integer(r["tasks"], 1, 32)
        for key, limit in (("internal",internal_limit), ("psram",33554432)):
            values = r[key]
            if not isinstance(values, list) or len(values) != 4:
                raise ValueError("heap fields")
            free = integer(values[0], 1, limit)
            minima[key] = integer(values[1], 1, min(free, minima.get(key, limit)))
            integer(values[2], 1, free)
            integer(values[3], 0, 0)
        return tasks

    def resources(number):
        if not traced:
            return 0
        take("resource_phase", number)
        free = take("dma_free", positive=True, high=internal_limit)
        take("dma_largest", positive=True, high=internal_limit)
        minima["dma"] = take("dma_min", positive=True, high=min(free, minima.get("dma", free)))
        tasks = set()
        while rows and rows[0].get("event") == "STACK":
            r = record("STACK")
            if r["phase"] != number or r["task"] in tasks:
                raise ValueError("misplaced or duplicate task")
            integer(r["reserve"], 1, 64 * 1024)
            tasks.add(r["task"])
        return len(tasks)

    def station_phase(number):
        count = phase(number)
        if resources(number) != (count if traced else 0):
            raise ValueError("stack sample count")

    take("entropy_init_us",positive=True)
    take("entropy_ready",1)
    station_phase(1)
    take("resolver_rejected",2)
    for name in "cp_boot_version cp_chip cp_rpc_tag cp_transfer_size cp_version_rc cp_major cp_minor cp_patch cp_caps cp_ext_caps".split():
        take(name,13 if name == "cp_chip" else None, low=-2**31 if name == "cp_version_rc" else 0, high=2**32-1)
    take("ram_storage_rc",0)
    take("ram_storage_ack",1)
    marker("INPUT")
    take("station_ip_us",positive=True)

    station_phase(2)
    expected_timeout = case in ("pending-loss-timeout", "channel-loss-timeout")
    loss_case = case.removesuffix("-timeout")

    def negotiate():
        take("tcp_us",positive=True)
        take("tls_rng_calls",positive=True)
        take("tls_us",positive=True)
        if take("tls_version") not in (771,772):
            raise ValueError("TLS protocol")
        take("cipher",positive=True,high=65535)
        take("group",positive=True,high=65535)
        take("tls_certificate",1)
    def verified():
        for i in [1,2,3]:
            take("link_progress",i)
        take("certs_verified",1)
        if take("link_version") not in (4,5):
            raise ValueError("link version")
        take("CHANNEL_AUTHENTICATED",positive=True)
    def retire(heartbeat=True):
        if rows and rows[0]["event"] == "rx_peak_bytes":
            if not all(0 <= take(name) <= 4096 for name in ("rx_peak_bytes", "tx_peak_bytes")):
                raise ValueError("socket queue bound")
        if heartbeat:
            take("heartbeat_max_us",positive=True)
        take("retire_us")
        take("owned_workers",0)
        phase(5)
    early_rc = {"early-tls-deadline":33, "early-tcp-error":32, "early-pending-error":57,
                "early-link-deadline":33}.get(case)
    if early_rc is not None:
        if case == "early-tls-deadline":
            take("tcp_us",positive=True)
            take("tls_us",positive=True)
            if take("tls_version") not in (771,772):
                raise ValueError("TLS protocol")
            take("cipher",positive=True,high=65535)
            take("group",positive=True,high=65535)
        elif case != "early-tcp-error":
            negotiate()
            if case == "early-pending-error":
                take("pending_loss_requested",1)
            take("link_progress",1)
        retire(heartbeat=case != "early-tls-deadline")
    elif case in ("held","linger"):
        candidate = b"stress_setup_start\0" in app
        if candidate:
            setup = take("stress_setup_start",positive=True)
            connected = take("stress_setup_end",low=setup)
            take("stress_setup_rc",0)
            take("stress_ready_rc",0)
            ready = take("stress_ready_at",low=connected)
            if case == "linger":
                wait_enter = take("stress_wait_enter",low=ready)
                wait_exit = take("stress_wait_exit",low=wait_enter+1)
        if case == "linger":
            take("stress_native_bytes",positive=True,high=98304)
            take("stress_native_deferred",1)
            take("stress_close_rc",0)
        if not rows or rows[0].get("event") != "rx_peak_bytes":
            raise ValueError("stress queue measurements")
        retire()
        if candidate:
            io_start = take("stress_io_start",low=ready)
            submitted = take("stress_submitted",low=io_start)
            flushed = take("stress_flushed",low=submitted)
            reply = take("stress_io_end",low=flushed,high=io_start+450000)
            take("stress_io_rc",0)
            take("stress_io_charged",1)
            retire_start = take("stress_retire_start",low=reply)
        due = take("stress_due",positive=True)
        call = take("stress_call",low=due)
        returned = take("stress_return",low=call,high=due+500000)
        release = take("stress_release",low=call+750000)
        ack = take("stress_ack",low=release)
        take("stress_charged",1)
        take("stress_short",34)
        take("stress_denied",1)
        take("stress_beats",positive=True)
        io_end = take("stress_io",low=returned+1,high=release-1)
        if candidate and not (ready <= due and returned <= io_start and io_end == reply
                and retire_start <= ack and (case != "linger" or wait_enter <= due <= reply < wait_exit <= release)):
            raise ValueError("unmatched stress lifetime")
    elif case == "cold":
        take("cold_denied",1)
        phase(5)
    elif case == "underlay":
        take("tcp_us",positive=True)
        retire()
    else:
        if case == "fault":
            take("tcp_us",positive=True)
            take("tls_rng_calls",positive=True)
            take("tls_us",positive=True)
            if take("tls_version") not in (771,772):
                raise ValueError("TLS protocol")
            take("cipher",positive=True,high=65535)
            take("group",positive=True,high=65535)
            take("post_kx_fault_armed",1)
            marker("ENTROPY_FATAL")
            marker("FATAL_BOOT_HELD")
        else:
            negotiate()
            if case == "identity":
                for i in [1,2,3]: take("link_progress",i)
                take("identity_rejected",1)
            elif loss_case == "pending-loss":
                take("pending_loss_requested",1)
                if rows and rows[0]["event"] == "link_progress": take("link_progress",1)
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
                take("loss_event_to_return_us",low=-2**63)
                take("station_loss_observed",1)
                take("station_reconnected",1)
                negotiate()
                if expected_timeout:
                    take("link_progress", 1)
                else:
                    verified()
                retire()
    if case != "fault":
        stacks = resources(6)
        count = phase(6)
        if traced and stacks != count:
            raise ValueError("shutdown stack sample count")
        take("storage_calls",0)
        result = record("result")
        rc = early_rc or (33 if expected_timeout else 0)
        if (result != dict(event="result",status="FAIL" if rc else "PASS",rc=rc,alloc_fail=0)
                or type(result["rc"]) is not int or type(result["alloc_fail"]) is not int):
            raise ValueError("terminal failure")
    if rows:
        raise ValueError("unexpected trailing event")
    return dict(case=case, outcome=(f"observed failure {early_rc}" if early_rc else "reconnect-link-timeout" if expected_timeout else
                                   "expected-fatal-stop" if case == "fault" else "pass"),
                elf_sha256=elf, application_sha256=digest(app), uart_sha256=digest(capture), wire="pending")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("uart", type=Path)
    p.add_argument("case", choices=CASES)
    a = p.parse_args()
    print(json.dumps(validate(a.folder, a.uart.read_bytes(), a.case), indent=2))
