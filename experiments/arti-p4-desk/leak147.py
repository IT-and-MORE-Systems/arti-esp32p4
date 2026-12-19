"""#147 (LAB ONLY): case L, per stop/wipe/start cycle, from a desk capture of r145a.

For every `region_wipe` (after a stop): the blocks and bytes the start left (`left_blocks`,
`left_bytes`), per activity the live blocks and bytes of the `SG145 act` rows that follow
(only activities with blocks), then the next `mem` row's internal RAM [free, lowest, largest],
the next `mem_tor` row's Rust heap blocks, `region.sync` and `region.tls`. Sizes, counts and
activity names only; the capture stays private.

  python -B leak147.py PRIVATE/runs/RUN/device.uart
"""
import json
import sys


def rows(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            i = line.find("{")
            if i < 0:
                continue
            try:
                yield json.loads(line[i:])
            except ValueError:
                continue


def main(path):
    cycles, cur = [], None
    for r in rows(path):
        ev = r.get("event")
        if ev == "region_wipe":
            cur = {"tag": r.get("tag"), "left_blocks": r.get("left_blocks"), "left_bytes": r.get("left_bytes"),
                   "rc": r.get("rc"), "act": {}, "internal": None, "rust_blocks": None, "sync": None, "tls": None}
            cycles.append(cur)
        elif cur is None:
            continue
        elif ev == "act" and r.get("tag") == cur["tag"] and r.get("live_n"):
            cur["act"].setdefault(r["act"], [r["live_n"], r["live_b"]])
        elif ev == "mem" and cur["internal"] is None:
            cur["internal"] = r.get("internal")
        elif ev == "mem_tor" and cur["rust_blocks"] is None:
            cur["rust_blocks"] = r.get("blocks")
            reg = r.get("region", {})
            cur["sync"], cur["tls"] = reg.get("sync"), reg.get("tls")
    for i, c in enumerate(cycles, 1):
        print(i, json.dumps(c))


if __name__ == "__main__":
    main(sys.argv[1])
