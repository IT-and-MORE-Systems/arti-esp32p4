"""#092 A2: TCP connects per start of stock Arti 2.9.0 on the PC (LAB ONLY).

  python stock092.py ARTI_EXE WORKDIR cold|warm OUT.json [hold_s]

Runs `arti proxy` (SOCKS on loopback only) with its state and cache in
WORKDIR (cold: both emptied first), and counts every TCP connect attempt
Arti logs ("Connecting to", tor_chanmgr at debug; addresses are scrubbed by
Arti's safe logging). Counts at "Sufficiently bootstrapped" and hold_s
seconds later (default 120, the board's start_connects row). No stream is
made. Prints and writes counts only.
"""
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

arti, work, mode, out = sys.argv[1], Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
hold = float(sys.argv[5]) if len(sys.argv) > 5 else 120.0
assert mode in ("cold", "warm")
if mode == "cold":
    for d in ("state", "cache"):
        shutil.rmtree(work / d, ignore_errors=True)
work.mkdir(parents=True, exist_ok=True)
cfg = work / "arti.toml"
cfg.write_text(f"""# #092 A2: stock Arti 2.9.0, SOCKS on loopback only, connect attempts logged.
[storage]
cache_dir = "{(work / 'cache').as_posix()}"
state_dir = "{(work / 'state').as_posix()}"
[proxy]
socks_listen = 19192
[logging]
console = "info,tor_chanmgr::transport::default=debug"
""")
t0 = time.monotonic()
events = {"connects": [], "boot": None}
proc = subprocess.Popen([arti, "proxy", "-c", str(cfg)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace")


def pump():
    for line in proc.stdout:
        t = time.monotonic() - t0
        if "Connecting to" in line:
            events["connects"].append(t)
        if "Sufficiently bootstrapped" in line and events["boot"] is None:
            events["boot"] = t


threading.Thread(target=pump, daemon=True).start()
end = t0 + 600
while time.monotonic() < end:
    if events["boot"] is not None and time.monotonic() - t0 >= events["boot"] + hold:
        break
    time.sleep(0.2)
proc.terminate()
try:
    proc.wait(15)
except subprocess.TimeoutExpired:
    proc.kill()
b = events["boot"]
res = {"build": "arti 2.9.0 (tag arti-v2.9.0, 1feb307), default features + static-sqlite (D:/t88/stock-arti)",
       "mode": mode, "bootstrapped_s": round(b, 1) if b is not None else None,
       "connects_at_bootstrapped": sum(1 for c in events["connects"] if b is not None and c <= b),
       f"connects_at_bootstrapped_plus_{int(hold)}s": sum(1 for c in events["connects"] if b is not None and c <= b + hold),
       "connects_total": len(events["connects"])}
print(json.dumps(res))
out.write_text(json.dumps(res, indent=1) + "\n")
