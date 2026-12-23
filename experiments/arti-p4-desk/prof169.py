"""#169 (LAB ONLY): where Tor's threads were between a stop and "stopped" (rows P169 of `torstopprof 1`), by addr2line.
  python -B prof169.py PRIVATE RUN ELF ADDR2LINE [STOP]   names of functions only"""
import re
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path


def main():
    root, run, elf, a2l = Path(sys.argv[1]), *sys.argv[2:5]
    t = (root / "runs" / run / "device.uart").read_bytes().decode("latin1")
    parts = re.split(r'"event":"prof","samples":\d+', t)[1:]
    names = re.findall(r'"event":"stop_at","where":"([^"]+)"[^\n]*?"stopped_ms":(\d+)', t)
    for i, p in enumerate(parts):
        if len(sys.argv) > 5 and i != int(sys.argv[5]):
            continue
        rows = [l.split() for l in re.findall(r'P169 ([^\r\n]+)', p)]
        adr = sorted({a for r in rows for a in r[3:] if re.fullmatch(r"[0-9a-f]{8}", a)})
        out = subprocess.run([a2l, "-e", elf, "-f", "-C", *adr], capture_output=True, text=True).stdout.splitlines()
        fn = {a: re.sub(r"<[^<>]*>|::h[0-9a-f]{16}", "", re.sub(r"<[^<>]*>", "", out[2 * k])) for k, a in enumerate(adr)}
        print(f"== stop {i} {names[i] if i < len(names) else ''} samples {len(rows)}")
        last = None
        for r in rows:
            chain = list(OrderedDict.fromkeys(fn.get(a, a)[-60:] for a in r[3:]))[:8]
            if chain[:3] != last:
                print(f"{r[1]:>5} c{r[0]} {r[2]:<9}", " < ".join(chain))
            last = chain[:3]


if __name__ == "__main__":
    main()
