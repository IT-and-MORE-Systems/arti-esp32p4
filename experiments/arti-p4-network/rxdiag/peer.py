"""Serve one preparation exchange on the declared private hotspot address."""
import argparse
import json
from pathlib import Path
import socket
import sys
import time
import ipaddress

def serve(listener, station_check, deadline=12, record=lambda name: None):
    listener.settimeout(deadline)
    with listener.accept()[0] as conn:
        record("accept")
        station_check(ipaddress.IPv4Address(conn.getpeername()[0]))
        record("validated")
        conn.settimeout(4)
        if conn.recv(1)!=b"P":
            raise ValueError("unexpected preparation byte")
        record("request")
        start=time.monotonic_ns()
        conn.sendall(b"P")
        elapsed=(time.monotonic_ns()-start)//1000
        record("echo")
        conn.settimeout(12)
        try:
            if conn.recv(1):
                raise ValueError("unexpected second request")
        except ConnectionResetError:
            record("reset")
        else:
            record("eof")
        return {"role":"preparation","echo_submit_us":elapsed}

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from local_campaign import endpoint
    from hotspot_station import station_checker
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("inventory",type=Path)
    a=p.parse_args()
    cfg=json.loads(a.inventory.read_bytes())
    if cfg.get("capture_mode")!="hotspot" or cfg.get("lease_policy")!="observed-station":
        raise ValueError("expected observed station")
    host,_=endpoint(cfg)
    with socket.socket() as listener:
        listener.bind((str(host),cfg["port"]))
        listener.listen(1)
        print(json.dumps(serve(listener,station_checker(cfg),120)))
