"""#096: simplego_tor_status.h must never carry identifying fields.

The header's two snapshot structs, its functions and the raw copy behind
them (rust/status.rs Raw, its C mirror in sg_tor_status.c) are compared with
fixed allow lists; a new field or function fails the test until a reviewer
adds it here. Names that look like identities, addresses, names, keys or
times of activity fail even when allowed by mistake. The struct sizes are
computed with the C layout rules (sg_tor_status.c checks the same sizes and
offsets at build time).

Run: python -m unittest components/simplego_tor/test/test_status_header.py
SPDX-License-Identifier: AGPL-3.0
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "include" / "simplego_tor_status.h"
RUST = ROOT / "rust" / "status.rs"
C_MIRROR = ROOT / "sg_tor_status.c"

PUBLIC = [
    ("uint16_t", "version"), ("uint8_t", "phase"), ("uint8_t", "progress"), ("uint8_t", "blocked"),
    ("uint8_t", "exit_path"), ("bool", "tor_ready"), ("bool", "tor_only"), ("uint32_t", "leak_direct_tcp"),
    ("uint32_t", "leak_dns"), ("uint32_t", "leak_udp"),
]
UNLOCKED = [
    ("uint8_t", "clock_relays_heard"), ("uint8_t", "clock_relays_agree"), ("uint16_t", "clock_spread_ds"),
    ("int16_t", "dir_age_min"), ("uint16_t", "dir_relays"), ("uint16_t", "phase_done"), ("uint16_t", "phase_total"),
    ("uint8_t", "dir_update_pct"), ("uint8_t", "guards_usable"), ("uint16_t", "circuits_open"),
    ("uint16_t", "onion_streams"), ("uint8_t", "link_type"), ("uint8_t", "reserved"), ("uint16_t", "reconnects"),
    ("uint16_t", "tor_heap_half_mb"), ("uint32_t", "uptime_min"),
]
# #105: v2 is v1 in place plus the estimate (no other field).
PUBLIC_V2 = PUBLIC + [("uint16_t", "eta_s"), ("uint8_t", "eta_basis"), ("uint8_t", "reserved")]
SIZES = {"sg_tor_status_public_t": 20, "sg_tor_status_unlocked_t": 28, "sg_tor_status_public_v2_t": 24}
FUNCTIONS = {
    "simplego_tor_status_init", "simplego_tor_status_public", "simplego_tor_status_unlocked",
    "simplego_tor_status_set_callback", "simplego_tor_status_link", "simplego_tor_status_set_net_counts",
    "simplego_tor_phase_name", "simplego_tor_status_public_v2",
}
RAW = [
    "svc", "stage", "conn_ok", "pct", "next_stage", "next_pct", "dir_stored", "exit", "arti_blocked",
    "clock_blocked", "arti_ready", "pad0", "clock_heard", "clock_agree", "stage_done", "stage_total",
    "clock_spread_ms", "dir_relays", "guards_usable", "circ_open", "circ_built", "onion_streams", "pad1", "pad2",
    "dir_age_s", "heap",
]
# Parts of a name (split at "_") that never belong in these structs.
FORBIDDEN = {
    "fingerprint", "fp", "id", "ids", "identity", "ed25519", "rsa", "addr", "address", "ip", "ipv4", "ipv6",
    "host", "hostname", "name", "nickname", "country", "cc", "geo", "key", "keys", "cert", "certs", "secret",
    "onionaddr", "hsid", "timestamp", "ts", "at", "when", "last", "server", "port", "mac", "ssid", "url",
}
SIZE = {"bool": 1, "uint8_t": 1, "int8_t": 1, "uint16_t": 2, "int16_t": 2, "uint32_t": 4, "int32_t": 4,
        "uint64_t": 8, "int64_t": 8}


def c_struct(text, name):
    m = re.search(r"typedef struct \{([^{}]*)\}\s*" + re.escape(name) + r"\s*;", text, re.S)
    assert m, name
    body = re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S)
    fields = []
    for decl in body.split(";"):
        decl = " ".join(decl.split())
        if not decl:
            continue
        typ, rest = decl.split(" ", 1)
        fields += [(typ, n.strip()) for n in rest.split(",")]
    return fields


def c_layout(fields):
    off, align = 0, 1
    for typ, _ in fields:
        s = SIZE[typ]
        off = (off + s - 1) // s * s + s
        align = max(align, s)
    return (off + align - 1) // align * align


def forbidden(name):
    return [p for p in name.lower().split("_") if p in FORBIDDEN]


class StatusHeader(unittest.TestCase):
    def setUp(self):
        self.h = HEADER.read_text(encoding="utf-8")

    def test_public_fields_exact(self):
        self.assertEqual(c_struct(self.h, "sg_tor_status_public_t"), PUBLIC)

    def test_public_v2_fields_exact(self):
        self.assertEqual(c_struct(self.h, "sg_tor_status_public_v2_t"), PUBLIC_V2)
        self.assertIn("sizeof(sg_tor_status_public_v2_t) == 24", C_MIRROR.read_text(encoding="utf-8"))

    def test_v1_unchanged(self):
        # The Phone keeps a verbatim copy of v1 (4c8c3c3): its struct and version stay.
        self.assertIn("#define SG_TOR_STATUS_VERSION 1\n", self.h)
        self.assertEqual(c_struct(self.h, "sg_tor_status_public_t"), PUBLIC)

    def test_unlocked_fields_exact(self):
        self.assertEqual(c_struct(self.h, "sg_tor_status_unlocked_t"), UNLOCKED)

    def test_struct_sizes(self):
        for name, size in SIZES.items():
            self.assertEqual(c_layout(c_struct(self.h, name)), size, name)
        self.assertIn("sizeof(sg_tor_status_public_t) == 20", C_MIRROR.read_text(encoding="utf-8"))
        self.assertIn("sizeof(sg_tor_status_unlocked_t) == 28", C_MIRROR.read_text(encoding="utf-8"))

    def test_no_identifying_names(self):
        for typ, name in PUBLIC_V2 + UNLOCKED + [("", n) for n in RAW]:
            self.assertEqual(forbidden(name), [], name)

    def test_functions_exact(self):
        body = re.sub(r"/\*.*?\*/", "", self.h, flags=re.S)
        found = set(re.findall(r"\b(simplego_tor_\w+)\s*\(", body))
        self.assertEqual(found, FUNCTIONS)

    def test_raw_copy_fields_exact(self):
        rust = RUST.read_text(encoding="utf-8")
        m = re.search(r"pub struct Raw \{(.*?)\n\}", rust, re.S)
        self.assertTrue(m)
        names = re.findall(r"^\s*pub (\w+):", m.group(1), re.M)
        self.assertEqual(names, RAW)
        mirror = c_struct(C_MIRROR.read_text(encoding="utf-8"), "sgtor_raw_t")
        self.assertEqual([n for _, n in mirror], RAW)
        self.assertEqual(c_layout(mirror), 72)
        self.assertIn("pub const RAW_SIZE: usize = 72;", rust)

    def test_check_catches_additions(self):
        # The check itself: an added identity field fails both ways.
        added = self.h.replace("    uint32_t leak_udp;", "    uint32_t leak_udp;\n    uint8_t guard_fingerprint[20];")
        self.assertNotEqual(c_struct(added.replace("[20]", ""), "sg_tor_status_public_t"), PUBLIC)
        self.assertEqual(forbidden("guard_fingerprint"), ["fingerprint"])
        self.assertEqual(forbidden("exit_addr"), ["addr"])
        self.assertEqual(forbidden("last_seen_at"), ["last", "at"])


if __name__ == "__main__":
    unittest.main()
