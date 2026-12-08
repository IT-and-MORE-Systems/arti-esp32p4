"""Check source ownership and IDF/Hosted glue in the matched P4 ELF."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

def audit(elf, profile):
    required = {"getrandom::imp::getrandom_inner", "esp_random", "__wrap_esp_random", "__wrap_esp_fill_random", "platform_entropy_fill",
                "bootloader_random_enable", "esp_wifi_remote_set_storage", "__wrap_esp_wifi_remote_set_storage",
                "eh_host_wifi_set_storage", "esp_wifi_remote_set_config", "eh_host_wifi_set_config"}
    if profile == "linger":
        required.update(("sg58_linger_pending", "__wrap_sys_arch_sem_wait"))
    edges = {k:set() for k in required}
    symbols = set()
    assembly = subprocess.check_output(["riscv32-esp-elf-objdump","-dC",elf], text=True, encoding="utf-8")
    owner = ""
    for line in assembly.splitlines():
        label = re.match(r"^\s*[0-9a-f]+ <(.+)>:$",line)
        if label:
            owner = label[1]
            symbols.add(owner)
            continue
        target = re.search(r"<([^<>]+)>$",line)
        if target and target[1] in required:
            edges[target[1]].add(owner)
    for symbol, callers in {
        "esp_random":{"platform_source_read"},
        "bootloader_random_enable":{"platform_source_enable"},
        "__wrap_esp_wifi_remote_set_storage":{"esp_wifi_set_storage"},
        "eh_host_wifi_set_storage":{"__wrap_esp_wifi_remote_set_storage"},
        "esp_wifi_remote_set_storage":set(),
        "eh_host_wifi_set_config":{"esp_wifi_remote_set_config"},
    }.items():
        if edges[symbol] != callers:
            raise ValueError(f"{symbol} ownership: {sorted(edges[symbol])}")
    if not {"__wrap_esp_random","__wrap_esp_fill_random"} <= edges["platform_entropy_fill"]:
        raise ValueError("checked entropy entry")
    if not {"tcp_init","dhcp_create_msg"} <= edges["__wrap_esp_random"]:
        raise ValueError("lwIP word routing")
    if symbols & {"lwip_getaddrinfo","lwip_gethostbyname","getnameinfo","dns_enqueue","sntp_init","state_mount","state_set"}:
        # Some IDF libraries share the TU exporting h_errno; check the linked implementation.
        raise ValueError("unexpected linked resolver or state writer")
    if ("platform_arm_stuck_source" in symbols) != (profile == "fault"):
        raise ValueError("fault separation")
    crypto = any("ring::agreement" in k or "ring_core_0_17_14__x25519" in k for k in symbols)
    if crypto:
        ring_fill = "<ring::rand::SystemRandom as ring::rand::SecureRandom>::fill"
        rustls_fill = "<rustls::crypto::ring::Ring as rustls::crypto::SecureRandom>::fill"
        if not {ring_fill, rustls_fill} <= edges["getrandom::imp::getrandom_inner"]:
            raise ValueError("unverified ring or Rustls fill path")
        if "getrandom::imp::getrandom_inner" not in edges["__wrap_esp_fill_random"]:
            raise ValueError("getrandom bypassed the checked fill adapter")
    for symbol, enabled in (("network_stress", profile in ("held", "linger")), ("sg58_linger_pending", profile == "linger"), ("__wrap_sys_arch_sem_wait", profile == "linger")):
        if (symbol in symbols) != enabled:
            raise ValueError("stress separation: " + symbol)
    if profile == "linger" and (edges["sg58_linger_pending"] != {"lwip_netconn_do_close_internal"} or
                                "tcpip_send_msg_wait_sem" not in edges["__wrap_sys_arch_sem_wait"]):
        raise ValueError("native observation points missing from linked close path")
    if crypto != (profile != "underlay"):
        raise ValueError("TLS curve implementation profile")
    return {"elf_sha256":hashlib.sha256(elf.read_bytes()).hexdigest(),"profile":profile,
            "callers":{k:sorted(v) for k,v in sorted(edges.items())}}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile", choices=["underlay","channel","fault","held","linger"])
    p.add_argument("elf",type=Path)
    args = p.parse_args()
    print(json.dumps(audit(args.elf, args.profile), indent=2))
