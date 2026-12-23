"""#167 (LAB ONLY): figures of the stop cases of one or more captures (counts and times only).
  python -B sum167.py PRIVATE RUN [RUN ...]"""
import json
import re
import sys
from pathlib import Path

ROW = re.compile(r'(SG\d+) (\{"event":.*\})')
KEEP = {"stop_case", "case_restart", "tor_stopped", "start_stopped", "linkloss", "region_wipe", "dir_loaded", "bootstrapped",
        "clock_ready", "clock_not_ready", "torstart", "dir_saved", "dir_response", "link", "eth_link"}


def main():
    root = Path(sys.argv[1])
    for run in sys.argv[2:]:
        text = (root / "runs" / run / "device.uart").read_bytes().decode("latin1")
        print(f"== {run}: panic {text.count('Guru Meditation') + text.count('stack overflow')}, "
              f"stopped diffs {text.count('apply to input')}, wipes not clean {len(re.findall(r'.intact.:(?!1)', text))}, "
              f"refused>0 {len(re.findall(r'.refused.:[1-9]', text))}")
        for line in text.splitlines():
            m = ROW.search(line)
            if not m:
                continue
            try:
                r = json.loads(m[2])
            except ValueError:
                continue
            if r["event"] == "phase":
                print("   phase", r.get("phase"), r.get("ms"))
            elif r["event"] in KEEP:
                print("  ", r["event"], {k: v for k, v in r.items() if k != "event" and isinstance(v, (int, float, str, bool)) and k not in ("ip", "gw")})


if __name__ == "__main__":
    main()
