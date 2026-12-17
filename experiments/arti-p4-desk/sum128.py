"""#128 (LAB ONLY): as sum126.py, plus the #127 rows per boot: `cardphase` and `mdfault`
(the highest value of each counter over the boot's rows), `md_dropped` and
`saved.left_out` of the saves, `dir_save_waiting` by reason and `dir_save_error` by
message. Taken by pattern so a row cut in the capture still counts. Sizes, counts and
times only; the capture stays private.

  python -B sum128.py PRIVATE/runs/RUN
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sum124  # noqa: E402
import sum126  # noqa: E402


def rows127(path):
    out, cur = [], None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    any_boot = any(x.startswith("SG27") and '"event":"boot"' in x for x in lines)

    def fresh():
        return {"cardphase_max": None, "cardphase_last": None, "mdfault_max": None, "md_dropped": [], "left_out": [],
                "dir_save_waiting": {}, "dir_save_error": {}, "changed_on_the_card": 0}

    for line in lines:
        if line.startswith("SG27") and '"event":"boot"' in line:
            cur = fresh()
            out.append(cur)
        if cur is None:
            if any_boot:
                continue
            cur = fresh()
            out.append(cur)
        for key in ("cardphase", "mdfault"):
            for m in re.finditer(rf'"{key}":(\[[0-9,]+\])', line):
                v = json.loads(m.group(1))
                old = cur[f"{key}_max"]
                # cardphase[5] is the holder now, not a counter
                cur[f"{key}_max"] = v if old is None else [max(a, b) for a, b in zip(old, v)]
                if key == "cardphase":
                    cur["cardphase_last"] = v
        for key in ("md_dropped", "left_out"):
            for m in re.finditer(rf'"{key}":([0-9]+|\[[0-9,]*\])', line):
                cur[key].append(json.loads(m.group(1)))
        cur["changed_on_the_card"] += line.count("microdescriptor changed on the card")
        for event, field in (("dir_save_waiting", "reason"), ("dir_save_error", "error")):
            if f'"event":"{event}"' in line:
                m = re.search(rf'"(?:{field}|reason|error|message)":"([^"]{{0,120}})"', line)
                k = m.group(1) if m else "(unparsed)"
                cur[event][k] = cur[event].get(k, 0) + 1
    return out


def main():
    run = Path(sys.argv[1])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        sum126.main()
    out = json.loads(buf.getvalue())
    out["r127"] = rows127(run / "device.uart")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
