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
# #105: UNLOCKED v2 is v1 in place plus the vanguard mode and the primary Guards.
UNLOCKED_V2 = UNLOCKED + [("uint8_t", "vanguards_mode"), ("uint8_t", "guards_primary"), ("uint16_t", "version")]
SIZES = {"sg_tor_status_public_t": 20, "sg_tor_status_unlocked_t": 28, "sg_tor_status_public_v2_t": 24,
         "sg_tor_status_unlocked_v2_t": 32}
# #105: the device controls of simplego_tor_start.h: none returns an identity,
# an address, a name or a key (they return bytes or a result code).
START = ROOT / "include" / "simplego_tor_start.h"
START_FUNCTIONS = {
    "sgtor_set_start_ceiling", "sgtor_release_start_memory", "sgtor_set_dir_store", "sgtor_new_circuits",
    "sgtor_start_cancel",
    # #113, #130, #131: the region (bytes and counts only).
    "simplego_tor_set_arena", "simplego_tor_arena_stats", "simplego_tor_region_stats", "simplego_tor_region_wipe",
    "simplego_tor_need",  # #154
    "simplego_tor_stopped",  # #156: what of Tor still runs (bits and counts)
    "simplego_tor_set_exits",  # #172: a switch for exit connections (one bool in, nothing out)
}
# The start header's structs, field by field: sizes, counts and bits of this device's own memory and threads; nothing that names a relay, a
# destination or a moment. `used_at_start` is a byte count (the region's use when a start began), not a time.
START_STRUCTS = {
    "simplego_tor_arena_stats_t": "len used peak largest_free refused blocks refused_size biggest text_len list_len text_peak list_peak busy_refused",
    "simplego_tor_region_stats_t": "len used peak peak_since_boot largest_free blocks free_blocks refused refused_size biggest below_reserve reserve "
                                   "escaped escaped_bytes escaped_live starts used_at_start tor_block_bytes all_block_bytes",
    "simplego_tor_region_wipe_t": "len wiped metadata_free free_blocks left_blocks left_bytes not_wiped escaped_live threads_alive intact",
    "simplego_tor_stopped_t": "stopped running tasks threads dir_work",
    "simplego_tor_need_t": "version region met need have short_by block_need largest len",
}
FUNCTIONS = {
    "simplego_tor_status_init", "simplego_tor_status_public", "simplego_tor_status_unlocked",
    "simplego_tor_status_set_callback", "simplego_tor_status_link", "simplego_tor_status_set_net_counts",
    "simplego_tor_phase_name", "simplego_tor_status_public_v2", "simplego_tor_status_unlocked_v2",
    # #133: the estimate with its basis, progress and uncertain flag (no identity).
    "simplego_tor_status_eta",
}
RAW = [
    "svc", "stage", "conn_ok", "pct", "next_stage", "next_pct", "dir_stored", "exit", "arti_blocked",
    "clock_blocked", "arti_ready", "vanguards", "clock_heard", "clock_agree", "stage_done", "stage_total",
    "clock_spread_ms", "dir_relays", "guards_usable", "circ_open", "circ_built", "onion_streams", "guards_primary", "pad2",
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

    def test_unlocked_v2_fields_exact(self):
        self.assertEqual(c_struct(self.h, "sg_tor_status_unlocked_v2_t"), UNLOCKED_V2)
        self.assertIn("sizeof(sg_tor_status_unlocked_v2_t) == 32", C_MIRROR.read_text(encoding="utf-8"))

    def test_start_header_exact(self):
        st = START.read_text(encoding="utf-8")
        body = re.sub(r"/\*.*?\*/", "", st, flags=re.S)
        found = set(re.findall(r"\b((?:simplego_tor|sgtor)_\w+)\s*\(", body))
        self.assertEqual(found, START_FUNCTIONS)
        # New circuits and the cancel return a result code only.
        self.assertIn("int sgtor_new_circuits(void);", st)
        self.assertIn("int sgtor_start_cancel(uint32_t timeout_ms);", st)
        # #108: no lending in the API. The structs that came since (#113 to #156) are fixed field by field.
        self.assertNotIn("lend", body.lower())
        self.assertEqual(body.count("struct"), len(START_STRUCTS))
        for name, fields in START_STRUCTS.items():
            found = [n for _, n in c_struct(st, name)]
            self.assertEqual(found, fields.split(), name)
            self.assertEqual([n for n in found if forbidden(n) and n != "used_at_start"], [], name)

    def test_user_renewal_not_a_reconnect(self):
        # #105: the RECONNECTING after sgtor_new_circuits is not counted.
        c = C_MIRROR.read_text(encoding="utf-8")
        self.assertIn("p == SG_TOR_PHASE_RECONNECTING && !user_renew", c)

    def test_unlocked_fields_exact(self):
        self.assertEqual(c_struct(self.h, "sg_tor_status_unlocked_t"), UNLOCKED)

    def test_struct_sizes(self):
        for name, size in SIZES.items():
            self.assertEqual(c_layout(c_struct(self.h, name)), size, name)
        self.assertIn("sizeof(sg_tor_status_public_t) == 20", C_MIRROR.read_text(encoding="utf-8"))
        self.assertIn("sizeof(sg_tor_status_unlocked_t) == 28", C_MIRROR.read_text(encoding="utf-8"))

    def test_no_identifying_names(self):
        for typ, name in PUBLIC_V2 + UNLOCKED_V2 + [("", n) for n in RAW]:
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
