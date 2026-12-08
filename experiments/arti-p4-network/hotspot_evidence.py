"""Private hotspot association and lease evidence from the owned Windows session."""
import ipaddress
import json
import math
import time
import re
import subprocess

from capture_analysis import decoder


def observed_departure(folder, station_mac, accepted_at):
    # The observer flushes one JSON line per sample. Ignore an in-flight line.
    present = False
    try:
        data = (folder/"tether.jsonl").read_bytes()
    except FileNotFoundError:
        return False
    previous = None
    for line in data.split(b"\n")[:-1]:
        row = json.loads(line)
        if not math.isfinite(row["ms"]) or row["ms"] > time.time()*1000+1:
            return False
        if row["ms"] < (accepted_at-.5)*1000:
            continue
        clients = {mac.replace("-", ":").lower() for mac in row["clients"]}
        stamp = row["ms"]/1000
        if previous is not None and not 0 <= stamp-previous <= 2:
            present = False
        previous = stamp
        if clients == {station_mac}:
            present = True
        elif not clients and present and stamp >= accepted_at:
            return True
        else:
            present = False
    return False


def station_lease(folder):
    # A sole client on a new private session plus a DHCP ACK ties the original
    # station address to the data-path view. Never infer it from Ethernet NAT.
    history = [json.loads(row) for row in (folder / "tether.jsonl").read_bytes().splitlines()]
    clients = {mac.replace("-", ":").lower() for row in history for mac in row["clients"]}
    out = subprocess.check_output(
        decoder() + ["-r", str(folder / "hotspot.pcapng"), "-Y", "dhcp.option.dhcp == 5",
         "-T", "fields", "-e", "dhcp.hw.mac_addr", "-e", "dhcp.ip.your",
         "-e", "ip.src", "-e", "eth.src"], stderr=subprocess.DEVNULL, timeout=30)
    leases = {tuple(line.split("\t")) for line in out.decode("ascii").splitlines()}
    if not leases or any(len(row) != 4 for row in leases):
        raise ValueError("missing hotspot DHCP lease")
    sources = {(mac,server,adapter) for mac,ip,server,adapter in leases}
    if len(sources) != 1:
        raise ValueError("ambiguous hotspot DHCP station or server")
    mac, server, adapter = sources.pop()
    if not re.fullmatch(r"(?:[a-f0-9]{2}:){5}[a-f0-9]{2}", mac):
        raise ValueError("invalid station address")
    addresses = sorted({str(ipaddress.IPv4Address(ip)) for _,ip,_,_ in leases})
    return dict(station_mac=mac, board=addresses[0], observed_addresses=addresses,
                dhcp_server=server, bssid=adapter), clients, history


def association(folder, cfg, receipt, case, observation):
    from local_campaign import sha
    if receipt.get("tether_sha256") != sha((folder / "tether.jsonl").read_bytes()):
        return False
    lease, clients, history = observation
    if clients != {lease["station_mac"]} or any(cfg.get(k) != lease[k] for k in ("station_mac","dhcp_server","bssid")):
        return False
    occupied = False
    epochs = 0
    times = [row["ms"]/1000 for row in history]
    if not times or times[0] > receipt["boot"] or times[-1] < receipt["stopped"] - .5:
        return False
    if any(not 0 <= t2-t1 <= 2 for t1,t2 in zip(times,times[1:])):
        return False
    for row in history:
        if not receipt["boot"] <= row["ms"]/1000 <= receipt["terminal"]:
            continue
        seen = bool(row["clients"])
        epochs += seen and not occupied
        occupied = seen
    return epochs == (2 if case.endswith("-loss") else 1)
