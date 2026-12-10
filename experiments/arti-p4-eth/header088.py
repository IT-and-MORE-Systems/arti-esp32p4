"""#088 B1 header proof (LAB ONLY).

usage: header088.py STOCK_DIRREQ_JSON [STOCK_DIRREQ_JSON...] --board PRIVATE_088 OUT_JSON

Compares the Accept-Encoding line of every directory request a stock Arti 2.9.0 build
logged on the PC (tag arti-v2.9.0 plus one `lab088` tracing line in
tor-dirclient util::encode_request) with every request the board logged in its COM8
receipts (same line, same place). Keyed by request kind (path) and the names of the
other headers; the bytes are compared as hex. Only paths, header names and the header
bytes are written.
"""
import json
from pathlib import Path
import sys


def rows_of(items, source):
    out = []
    for q in items:
        headers = q["headers"] if isinstance(q["headers"], list) else json.loads(q["headers"])
        out.append((q["path"], tuple(headers), q["accept_encoding_hex"], source))
    return out


def main():
    args = sys.argv[1:]
    i = args.index("--board")
    stock_files, private, out = args[:i], Path(args[i + 1]), Path(args[i + 2])
    stock = []
    for f in stock_files:
        data = json.loads(Path(f).read_text(encoding="utf-8-sig"))
        stock += rows_of(data["requests"] if isinstance(data, dict) else data, Path(f).stem)
    board = []
    for p in sorted((private / "runs").glob("*/receipt.json")):
        board += rows_of(json.loads(p.read_text())["dirreq"], p.parent.name)
    kinds = sorted({(r[0], r[1]) for r in stock + board})
    table, identical = [], True
    for path, headers in kinds:
        s = sorted({r[2] for r in stock if (r[0], r[1]) == (path, headers)})
        b = sorted({r[2] for r in board if (r[0], r[1]) == (path, headers)})
        same = len(s) == 1 and s == b
        if s and b:
            identical &= same
        table.append({"path": path, "other_headers": [h for h in headers if h != "accept-encoding"],
                      "stock_hex": s, "board_hex": b,
                      "stock_requests": sum(1 for r in stock if (r[0], r[1]) == (path, headers)),
                      "board_requests": sum(1 for r in board if (r[0], r[1]) == (path, headers)),
                      "byte_identical": same if s and b else None,
                      "text": [bytes.fromhex(h).decode() for h in sorted(set(s + b))]})
    data = {"assignment": "088", "stock": "arti 2.9.0 (tag arti-v2.9.0, 1feb307), default features + static-sqlite,"
                                          " one lab088 log line in tor-dirclient util.rs",
            "stock_runs": [Path(f).stem for f in stock_files],
            "board_runs": sorted({r[3] for r in board}),
            "every_kind_seen_on_both_identical": identical, "kinds": table}
    out.write_text(json.dumps(data, indent=1) + "\n")
    for t in table:
        print(t["path"], t["other_headers"], t["stock_requests"], t["board_requests"], t["byte_identical"])
    print("identical where both sent:", identical)


if __name__ == "__main__":
    main()
