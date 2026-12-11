"""#094 reachability probe (LAB ONLY): TCP to one of our relays through a Tor exit.

  probe094.py ROOT [--relay dns|onion] [--count 3] [--gap 120]

The PC's Tor Expert Bundle (the #086 copy) runs with CircuitStreamTimeout 30
and each probe gives up after 28 s, so one probe is at most one exit
connection to the relay (the #094 connection budget). A probe passes when the
exit reports the TCP connection to the relay as made (SOCKS5 reply 0); it is
closed at once, nothing is sent. The relay's name is read from
ROOT/relays.json and never printed; results go to ROOT/exit-ledger.jsonl
(time, source, relay kind, result) and to stdout without names.
"""
import argparse
import json
from pathlib import Path
import socket
import struct
import subprocess
import time

TOR_EXE = "D:/t86/torbundle/bundle/tor/tor.exe"
TORRC = "D:/t86/torbundle/torrc"
TOR_SOCKS = 9056
PROBE_TIMEOUT = 28


def ledger(root, entry):
    with (root / "exit-ledger.jsonl").open("a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")


def socks_connect(host, port, timeout):
    """SOCKS5 CONNECT by name (the exit resolves it). Returns the reply code or
    a negative local error: -1 timeout, -2 SOCKS failure."""
    s = socket.create_connection(("127.0.0.1", TOR_SOCKS), timeout=timeout)
    try:
        s.settimeout(timeout)
        s.sendall(b"\x05\x01\x00")
        if s.recv(2) != b"\x05\x00":
            return -2
        name = host.encode()
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack(">H", port))
        head = s.recv(4)
        if len(head) < 2:
            return -2
        return head[1]
    except socket.timeout:
        return -1
    finally:
        s.close()


def start_tor(log_path, onion_only=False):
    socks = f"127.0.0.1:{TOR_SOCKS}" + (" OnionTrafficOnly" if onion_only else "")
    log = open(log_path, "wb")
    tor = subprocess.Popen([TOR_EXE, "-f", TORRC, "SocksPort", socks, "CircuitStreamTimeout", "30",
                            "Log", "notice stdout"], stdout=log, stderr=subprocess.STDOUT)
    for _ in range(600):
        if b"Bootstrapped 100%" in Path(log_path).read_bytes():
            return tor
        time.sleep(1)
    tor.kill()
    raise SystemExit("FAIL PC Tor did not bootstrap")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root", type=Path)
    p.add_argument("--relay", choices=("dns", "onion"), default="dns")
    p.add_argument("--count", type=int, default=3)
    p.add_argument("--gap", type=int, default=120)
    a = p.parse_args()
    relays = json.loads((a.root / "relays.json").read_text())
    r = relays[a.relay]
    host, port = (r["host"] if a.relay == "dns" else r["dns_host"]), r["port"]
    tor = start_tor(a.root / "probe-tor.log")
    results = []
    try:
        time.sleep(10)  # circuits after bootstrap
        for i in range(a.count):
            if i:
                time.sleep(a.gap)
            t0 = time.monotonic()
            code = socks_connect(host, port, PROBE_TIMEOUT)
            ms = round((time.monotonic() - t0) * 1000)
            entry = {"t": round(time.time()), "src": "pc-probe", "relay": a.relay, "ok": code == 0, "code": code, "ms": ms}
            ledger(a.root, entry)
            results.append(entry)
            print(json.dumps({k: entry[k] for k in ("relay", "ok", "code", "ms")} | {
                "at": time.strftime("%H:%M:%S", time.localtime(entry["t"]))}), flush=True)
    finally:
        tor.terminate()
        try:
            tor.wait(30)
        except subprocess.TimeoutExpired:
            tor.kill()
    print(json.dumps({"passed": sum(1 for e in results if e["ok"]), "of": len(results)}))


if __name__ == "__main__":
    main()
