"""D3: settled heap of the host twin by type, from a dhat profile (t-end = settled).

usage: heap_by_type.py dhat-heap.json [OUTPUT_JSON]

The profile comes from `host-warm ... warm streams hold=N` built with
`--features profile` (dhat as global allocator, symbols next to the binary).
Each live allocation site is put in one category by the first rule that matches a
frame of its call stack; the rules go from the most specific type to the most
general. Only sizes, counts and crate/function names are written.
"""
import collections
import json
import re
import sys

RULES = (
    ("microdescriptors", re.compile(r"add_microdesc|netdoc::doc::microdesc|::Microdesc\b|microdesc::")),
    ("relay entries", re.compile(r"netdoc::doc::netstatus|MdConsensus|RouterStatus|tor_netdir::|tor_dirmgr::state::.*consensus|parse_signed")),
    ("directory store (flash index)", re.compile(r"tor_dirmgr::storage|lab_snapshot|dirflash")),
    ("circuits and channels", re.compile(r"tor_proto::|tor_circmgr::|tor_chanmgr::|tor_guardmgr::|tor_hsclient::")),
    ("buffers and TLS", re.compile(r"tokio::|futures_rustls|rustls|bytes::|tor_rtcompat|tor_memquota|p4_tor::(wire|live)|futures")),
)
NOISE = re.compile(r"^(alloc::|core::|std::|dhat::|backtrace::|hashbrown|<|_|hashbrown::|slotmap)|raw_vec|finish_grow|grow_one|grow_amortized|reserve|Box|Arc::new|Vec<|clone|to_vec|collect|extend|from_iter|from_elem|with_capacity|map::|ptr::|iter::|ops::")


def name(frame):
    m = re.match(r"0x[0-9a-f]+: (.*?) \(", frame)
    return (m.group(1) if m else frame)


def site(fs):
    for f in fs:
        n = name(f)
        if not NOISE.search(n):
            return re.sub(r"<.*", "", n)[:80]
    return name(fs[-1])[:80] if fs else "?"


def category(fs):
    text = "\n".join(name(f) for f in fs)
    for cat, rx in RULES:
        if rx.search(text):
            return cat
    return "other"


def main():
    d = json.load(open(sys.argv[1]))
    ft, pps = d["ftbl"], d["pps"]
    cats = collections.defaultdict(lambda: {"bytes": 0, "blocks": 0, "sites": collections.Counter()})
    for p in pps:
        if p["eb"] <= 0:
            continue
        fs = [ft[i] for i in p["fs"]]
        c = cats[category(fs)]
        c["bytes"] += p["eb"]
        c["blocks"] += p["ebk"]
        c["sites"][(site(fs), p["ebk"], p["eb"] // max(p["ebk"], 1))] += p["eb"]
    total = sum(c["bytes"] for c in cats.values())
    out = {"settled_bytes": total, "peak_bytes_at_gmax": sum(p["gb"] for p in pps), "categories": {}}
    for cat, c in sorted(cats.items(), key=lambda kv: -kv[1]["bytes"]):
        out["categories"][cat] = {"bytes": c["bytes"], "blocks": c["blocks"],
                                  "top_sites": [{"site": s, "blocks": k, "bytes_each": e, "bytes": b}
                                                for (s, k, e), b in c["sites"].most_common(8)]}
    text = json.dumps(out, indent=1)
    if len(sys.argv) > 2:
        open(sys.argv[2], "w").write(text + "\n")
    for cat, c in out["categories"].items():
        print(f"{c['bytes']/1e6:7.2f} MB  {c['blocks']:7d} blocks  {cat}")
        for s in c["top_sites"][:5]:
            print(f"           {s['bytes']/1e6:6.2f} MB  {s['blocks']:6d} x {s['bytes_each']:8d}  {s['site']}")
    print(f"{total/1e6:7.2f} MB total live, {out['peak_bytes_at_gmax']/1e6:.2f} MB at the global peak")


main()
