"""#141: resolve the desk's caller tags against the image's own ELF.

    python tags141.py CAPTURE [CAPTURE ...] --elf BUILD/sg_desk_device.elf [--addr2line PATH]

Reads the SG141 rows of a board capture (`tag_site`: requests of 64 KiB or
more in Tor's region; `left_group`: blocks a start left after its stop;
`zones`: the owner of the largest live block) and prints, per row, the first
frames that are not the allocator's own, as function and file:line.

The addresses are code addresses of the image (return addresses found on the
caller's stack by sg_tor_arena.c tag_scan, no frame pointers): an address is
kept only when the instruction before it is a call (jal/jalr with ra, c.jal,
c.jalr), read from the ELF; stale words that are not return addresses drop out.
Nothing else from the capture is printed (sizes, counts, ms, thread names).
SPDX-License-Identifier: AGPL-3.0
"""
import argparse
import glob
import json
import os
import re
import struct
import subprocess
import sys

ALLOC = re.compile(r"sgtor_heap_|tag_made|tag_scan|leak_made|region_alloc|__wrap_heap_caps|heap_caps_|__rust_alloc|__rust_realloc|"
                   r"__rdl_|__rg_|alloc::alloc|alloc::raw_vec|RawVec|RawVecInner|finish_grow|grow_amortized|grow_one|"
                   r"reserve|do_reserve|p4_tor::alloc|Counting|lab_alloc|lab_realloc|tor_c_malloc|tor_c_calloc|"
                   r"tor_c_realloc|alloc::vec::Vec.*::with_capacity|alloc::boxed|exchange_malloc|"
                   r"pvPortMalloc|prvTaskCreate|xTaskCreate|pthread_create|esp_pthread")


class Elf:
    """The few parts of an ELF32 (little endian) needed: sections by address."""

    def __init__(self, path):
        self.f = open(path, "rb")
        h = self.f.read(52)
        if h[:4] != b"\x7fELF" or h[4] != 1:
            raise SystemExit("not an ELF32 file: " + path)
        shoff, = struct.unpack_from("<I", h, 32)
        shentsize, shnum = struct.unpack_from("<HH", h, 46)
        self.secs = []
        for i in range(shnum):
            self.f.seek(shoff + i * shentsize)
            s = struct.unpack("<IIIIIIIIII", self.f.read(40))
            sh_type, addr, off, size = s[1], s[3], s[4], s[5]
            if sh_type == 1 and addr and size:   # PROGBITS with an address
                self.secs.append((addr, off, size))

    def read(self, addr, n):
        for a, off, size in self.secs:
            if a <= addr and addr + n <= a + size:
                self.f.seek(off + addr - a)
                return self.f.read(n)
        return None


def after_call(elf, ra):
    """True if the instruction before `ra` is a call that sets ra."""
    w = elf.read(ra - 4, 4)
    if w:
        i, = struct.unpack("<I", w)
        if i & 3 == 3:
            op, rd = i & 0x7F, (i >> 7) & 0x1F
            if op in (0x6F, 0x67) and rd == 1:
                return True
    h = elf.read(ra - 2, 2)
    if h:
        c, = struct.unpack("<H", h)
        if c & 3 != 3:
            if c & 0xF07F == 0x9002 and (c >> 7) & 0x1F:   # c.jalr rs1
                return True
            if c & 0xE003 == 0x2001:                        # c.jal (RV32)
                return True
    return False


def find_addr2line(given):
    if given:
        return given
    home = os.path.expanduser("~")
    hits = sorted(glob.glob(os.path.join(home, ".espressif", "tools", "riscv32-esp-elf", "*", "riscv32-esp-elf", "bin",
                                         "riscv32-esp-elf-addr2line*")))
    if not hits:
        raise SystemExit("riscv32-esp-elf-addr2line not found: pass --addr2line")
    return hits[-1]


def resolve(a2l, elf_path, addrs):
    """address -> list of (function, file:line), innermost inline first."""
    out = {}
    if not addrs:
        return out
    r = subprocess.run([a2l, "-e", elf_path, "-f", "-C", "-i", "-a"] + ["0x%08x" % (a - 1) for a in addrs],
                       capture_output=True, text=True, check=True)
    cur = None
    lines = r.stdout.splitlines()
    k = 0
    while k < len(lines):
        l = lines[k]
        if l.startswith("0x"):
            cur = int(l, 16) + 1
            out[cur] = []
            k += 1
            continue
        fn = l
        loc = lines[k + 1] if k + 1 < len(lines) else "?"
        loc = re.sub(r".*[\\/]", "", loc)
        out.setdefault(cur, []).append((fn, loc))
        k += 2
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("captures", nargs="+")
    ap.add_argument("--elf", required=True)
    ap.add_argument("--addr2line")
    ap.add_argument("--frames", type=int, default=3, help="frames to show after the allocator's own")
    a = ap.parse_args()
    elf = Elf(a.elf)
    rows = []
    for c in a.captures:
        for line in open(c, encoding="utf-8", errors="replace"):
            if "SG141 {" not in line:
                continue
            try:
                j = json.loads(line[line.index("{"):])
            except ValueError:
                continue   # a row cut by another task's print
            if j.get("event") in ("tag_site", "left_group", "zones", "left_new"):
                rows.append(j)
    addrs = set()
    for j in rows:
        for h in j.get("at", []):
            v = int(h, 16)
            if v and after_call(elf, v):
                addrs.add(v)
    names = resolve(find_addr2line(a.addr2line), a.elf, sorted(addrs))

    def frames(j):
        out = []
        for h in j.get("at", []):
            v = int(h, 16)
            if v not in names:
                continue
            for fn, loc in names[v]:
                if ALLOC.search(fn):
                    continue
                out.append("%s (%s)" % (fn[:110], loc))
        return out[:a.frames] or ["(no frame outside the allocator)"]

    sites = {}
    for j in rows:
        if j["event"] == "tag_site":
            sites[j["site"]] = j   # the newest row of each site
    print("# requests of 64 KiB or more, by site (newest row each)")
    for i in sorted(sites):
        j = sites[i]
        print("site %d task %s: n %d live %d max %d B last %d B, %d KiB in all, life max %d ms last %d ms" % (
            i, j["task"], j["n"], j["live"], j["max_size"], j["last_size"], j["kib"], j["max_life_ms"], j["last_life_ms"]))
        for f in frames(j):
            print("    " + f)
    owners = [j for j in rows if j["event"] == "zones" and j["owner"][1] >= 0]
    if owners:
        print("# owner of the largest live block (by row tag, newest)")
        seen = {}
        for j in owners:
            seen[j["tag"]] = j
        for t, j in seen.items():
            print("%s: %d B, site %d, age %d ms" % (t, j["owner"][0], j["owner"][1], j["owner"][2]))
    print("# blocks a start left after its stop, by caller")
    for j in rows:
        if j["event"] == "left_new":
            print("%s: %d blocks, %d B, %d groups" % (j["tag"], j["blocks"], j["bytes"], j["groups"]))
        elif j["event"] == "left_group":
            print("  %d blocks, %d B (%d to %d B)" % (j["n"], j["bytes"], j["min"], j["max"]))
            for f in frames(j):
                print("    " + f)


if __name__ == "__main__":
    sys.exit(main())
