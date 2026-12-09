"""Split the flash image of a matched #080 build into Tor, Wi-Fi, ESP-IDF and lab code.

usage: flash_split.py ARTI_RUNTIME_PROBE.map   (riscv32-esp-elf-c++filt on PATH)

Every input section placed in the image (flash-mapped code and data, plus RAM
code and data loaded from flash; .bss-like sections are skipped) is assigned
to one group. Rust code compiled in a crate's own object belongs to that
crate's group. The final crate p4_tor also holds the generic code of all
crates, instantiated for the live runtime type; those sections are assigned
by the crates named in the demangled symbol (Tor first). Anonymous constant
data of p4_tor (string and table literals merged across crates) cannot be
attributed and is listed on its own.
"""
import collections
import re
import subprocess
import sys

GROUPS = (
    ("tor", ("arti_client", "tor_", "retry_error", "safelog", "oneshot_fused_workaround", "fs_mistrust",
             "fslock_guard", "slotmap_careful", "hashx", "equix", "caret", "web_time_compat", "dynosaur")),
    ("crypto/tls", ("ring", "rustls", "webpki", "curve25519", "ed25519", "x25519", "sha1", "sha2", "sha3",
                    "digest", "aes", "cipher", "ctr", "rsa", "num_bigint", "signature", "subtle", "zeroize",
                    "keccak", "block_buffer", "crypto_common", "der", "pkcs", "spki", "rand", "cmov", "polyval",
                    "universal_hash", "hmac", "hkdf", "typenum", "generic_array", "untrusted", "base64ct",
                    "const_oid", "futures_rustls", "webpki_roots", "rustls_pki_types", "ssh_", "uint",
                    "cpufeatures", "ghash", "chacha", "poly1305", "inout", "crypto_bigint")),
    ("async runtime", ("tokio", "futures", "async_trait", "pin_project", "async_broadcast", "event_listener",
                       "concurrent_queue", "async_channel", "postage", "slab", "parking_lot", "lock_api",
                       "crossbeam", "sync_wrapper", "atomic", "oneshot")),
    ("lab", ("p4_tor", "p4_network", "tracing_subscriber", "anyhow", "capability")),
    ("rust std", ("std", "core", "alloc", "compiler_builtins", "panic_abort", "rustc_demangle", "hashbrown",
                  "memchr", "adler2", "miniz_oxide")),
)
C_WIFI = ("libeh_", "libesp_wifi", "libwpa", "libespressif__esp_hosted", "libespressif__esp_wifi_remote",
          "libnet80211", "libpp", "libcore", "libphy", "libsdmmc", "libesp_driver_sdio", "libesp_driver_sdmmc")
C_NET = ("liblwip", "libesp_netif")


def group_of_crate(name):
    for group, prefixes in GROUPS:
        if name.startswith(prefixes):
            return group
    return "other deps"


def crate_of(obj):
    m = re.search(r"\(([a-z0-9_]+?)-[0-9a-f]{16}\.", obj)
    return m.group(1) if m else None


def classify(obj, symbol):
    crate = crate_of(obj)
    if crate is None:
        lib = obj.replace("\\", "/").split("/")[-1].split("(")[0]
        if lib.startswith(C_WIFI):
            return "wi-fi/hosted (C)"
        if lib.startswith(C_NET):
            return "lwip/netif (C)"
        if lib.startswith("libmain"):
            return "lab"
        return "esp-idf (C)"
    if crate != "p4_tor":
        return group_of_crate(crate)
    if not symbol:
        return "p4_tor constants (unattributed)"
    named = re.findall(r"([a-z_][a-z0-9_]*)\[[0-9a-f]+\]", symbol)
    for group, _ in GROUPS:
        if any(group_of_crate(n) == group for n in named):
            return group
    return group_of_crate(named[0]) if named else "lab"


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    rows, pending = [], None
    for line in open(sys.argv[1], errors="replace"):
        m = re.match(r"^ (\.[^\s]+)\s*$", line)
        if m:
            pending = m.group(1)
            continue
        m = re.match(r"^ (\.[^\s]+)?\s+0x([0-9a-f]{8})\s+0x([0-9a-f]+)\s+(\S+)", line)
        if not m:
            continue
        section, pending = m.group(1) or pending or "", None
        addr, size, obj = int(m.group(2), 16), int(m.group(3), 16), m.group(4)
        if size and 0x40000000 <= addr < 0x50000000 and not section.startswith(
                (".bss", ".sbss", ".tbss", ".noinit", "COMMON", ".ext_ram.bss")):
            rows.append((section, size, obj))
    mangled = [s.split(".", 2)[2] if s.count(".") >= 2 and "_R" in s else "" for s, _, _ in rows]
    symbols = subprocess.run(["riscv32-esp-elf-c++filt"], input="\n".join(mangled) + "\n",
                             capture_output=True, text=True, check=True).stdout.splitlines()
    totals = collections.Counter()
    for (_, size, obj), sym in zip(rows, symbols):
        totals[classify(obj, sym if sym and not sym.startswith("_R") else "")] += size
    total = sum(totals.values())
    for g, v in totals.most_common():
        print(f"{g:32s} {v:9d} {100 * v / total:5.1f} %")
    print(f"{'total':32s} {total:9d}")


if __name__ == "__main__":
    main()
