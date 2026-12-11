"""#095 onion probe (LAB ONLY): TLS to an SMP relay's onion address through the PC's Tor.

  probe095.py PRIVATE_095 KEY_FILE [--count 3] [--gap 75]

The onion name is read from PRIVATE_095/home-onion.txt and the relay's key hash
(the server fingerprint of its smp:// address) from KEY_FILE (relays.json of
#092, field dns.key); neither is printed. The PC's Tor Expert Bundle (the #086
copy) runs with OnionTrafficOnly: no exit stream is possible. A probe passes
when the TLS handshake completes with ALPN smp/1 and the SHA-256 of the chain's
CA certificate equals the relay's key hash; it is closed at once, nothing is
sent. Results (local time, ok, step, ms) go to PRIVATE_095/onion-ledger.jsonl
and stdout.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import socket
import ssl
import time

from probe094 import TOR_SOCKS, start_tor

TIMEOUT = 120


def socks_onion(host, port, timeout):
    s = socket.create_connection(("127.0.0.1", TOR_SOCKS), timeout=timeout)
    s.settimeout(timeout)
    s.sendall(b"\x05\x01\x00")
    if s.recv(2) != b"\x05\x00":
        s.close()
        return None, "socks"
    name = host.encode()
    s.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + port.to_bytes(2, "big"))
    head = s.recv(10)
    if len(head) < 2 or head[1] != 0:
        s.close()
        return None, f"socks_reply_{head[1] if len(head) > 1 else -1}"
    return s, None


def probe(host, port, key):
    t0 = time.monotonic()
    try:
        s, err = socks_onion(host, port, TIMEOUT)
    except (socket.timeout, OSError):
        return {"ok": False, "step": "connect_timeout", "ms": round((time.monotonic() - t0) * 1000)}
    if s is None:
        return {"ok": False, "step": err, "ms": round((time.monotonic() - t0) * 1000)}
    t_tcp = time.monotonic()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE          # identity: the CA fingerprint below
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_alpn_protocols(["smp/1"])
    try:
        t = ctx.wrap_socket(s, server_hostname=host)
        chain = t.get_unverified_chain() or []
        alpn = t.selected_alpn_protocol()
        version = t.version()
        t.close()
    except (ssl.SSLError, OSError) as e:
        s.close()
        return {"ok": False, "step": f"tls_{type(e).__name__}", "ms": round((time.monotonic() - t0) * 1000)}
    ca = chain[-1] if chain else None
    der = ca if isinstance(ca, bytes) else (ca.public_bytes() if ca is not None else b"")
    fp = base64.urlsafe_b64encode(hashlib.sha256(der).digest()).decode().rstrip("=")
    match = fp == key.rstrip("=")
    return {"ok": match, "step": "tls" if match else "tls_fingerprint_mismatch", "alpn": alpn, "tls": version,
            "chain": len(chain), "ms_tcp": round((t_tcp - t0) * 1000), "ms": round((time.monotonic() - t0) * 1000)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root", type=Path)
    p.add_argument("keyfile", type=Path)
    p.add_argument("--count", type=int, default=3)
    p.add_argument("--gap", type=int, default=75)
    a = p.parse_args()
    host = (a.root / "home-onion.txt").read_text().strip()
    key = json.loads(a.keyfile.read_text())["dns"]["key"]
    tor = start_tor(a.root / "probe-tor.log", onion_only=True)
    results = []
    try:
        for i in range(a.count):
            if i:
                time.sleep(a.gap)
            r = probe(host, 5223, key) | {"at": time.strftime("%Y-%m-%d %H:%M:%S")}
            with (a.root / "onion-ledger.jsonl").open("a") as f:
                f.write(json.dumps(r, sort_keys=True) + "\n")
            results.append(r)
            print(json.dumps(r), flush=True)
    finally:
        tor.terminate()
        try:
            tor.wait(30)
        except Exception:  # noqa: BLE001
            tor.kill()
    print(json.dumps({"passed": sum(1 for r in results if r["ok"]), "of": len(results)}))


if __name__ == "__main__":
    main()
