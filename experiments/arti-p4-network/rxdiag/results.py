"""Verify the case bindings and reduce private packets to relative, role-only timelines."""
import json
from decimal import Decimal
import ipaddress
from pathlib import Path
import subprocess
import sys
from contextlib import closing

from campaign import ARCHIVE, REV, EXPECTED, database, local, observe, read, save
from capture_analysis import decoder, inspect_export, dimensions
from hotspot_evidence import association, station_lease

def packets(path, cfg):
    fields = ("frame.interface_name frame.time_epoch eth.src eth.dst ip.src ip.dst tcp.srcport "
              "tcp.dstport tcp.stream tcp.seq tcp.ack tcp.len tcp.flags tcp.window_size tcp.payload").split()
    cmd = decoder()+["-r",str(path),"-o","tcp.relative_sequence_numbers:TRUE","-T","fields"]
    for field in fields:
        cmd += ["-e",field]
    raw = subprocess.check_output(cmd,stderr=subprocess.DEVNULL,timeout=60)
    start = None
    rows = []
    port = str(cfg["port"])
    bound = True
    for line in raw.decode().splitlines():
        iface,ts,src,dst,sip,dip,sp,dp,stream,seq,ack,n,flags,win,payload = line.split("\t")
        bound &= cfg["interface_guid"].strip("{}").lower() in iface.lower()
        if port not in (sp,dp):
            continue
        if sp == port and sip == cfg["host"] and dst == cfg["station_mac"]:
            role = "peer"
        elif dp == port and dip == cfg["host"] and src == cfg["station_mac"]:
            role = "board"
        else:
            continue
        ts = Decimal(ts)
        if start is None:
            start = ts
        rows.append(dict(ms=float((ts-start)*1000),sender=role,stream=int(stream),seq=int(seq),
                         ack=int(ack),length=int(n),flags=int(flags,16),window=int(win),
                         byte=("P" if payload.lower()=="50" else "other") if int(n) else None))
    return rows,bound and bool(raw)

def analyze(root,case):
    p = root/"hotspot"/case
    cfg = read(root/"hotspot/app.json")
    m,r,peer = (read(p/n) for n in ("manifest.json","receipt.json","peer.json"))
    with closing(database(root)) as db:
        charge = db.execute("SELECT manifest FROM cases WHERE name=?", (case,)).fetchone()
        cid, = db.execute("SELECT id FROM campaign").fetchone()
    if (charge != (local.sha(local.encoded(m)),) or m["campaign"] != cid or m["case"] != case
            or m["firmware_revision"] != REV or m["archive"] != ARCHIVE
            or m["inventory_sha256"] != local.sha(local.encoded(cfg))
            or (m["artifacts"]["arti_runtime_probe.bin"],m["artifacts"]["arti_runtime_probe.elf"]) != EXPECTED[case]):
        raise ValueError("unmatched case")
    for name,key in (("tether.jsonl","tether_sha256"),("device.uart","uart_sha256"),
                     ("hotspot.pcapng","capture_sha256"),("peer.json","peer_sha256"),("manifest.json","manifest_sha256")):
        if local.sha((p/name).read_bytes()) != r[key]:
            raise ValueError("receipt mismatch")
    raw = (p/"device.uart").read_bytes()
    device = [json.loads(v.removeprefix(b"SG27 ")) for v in raw.splitlines() if v.startswith((b"{",b"SG27 {"))]
    boots = [v["boot_elf"] for v in device if "boot_elf" in v]
    if boots != [EXPECTED[case][1]]:
        raise ValueError("unmatched recorded boot")
    events = {v["event"]:v["value"] for v in device if "value" in v}
    observed = observe.decode(raw,case)
    stages = [[int(v) for v in hit.groups()] for line in raw.splitlines() if (hit:=observe.ROW.fullmatch(line))]
    terminals = [v for v in device if v.get("event")=="result"]
    result = terminals[0] if len(terminals)==1 else None
    timeline,interface = packets(p/"hotspot.pcapng",cfg)
    assoc = False
    lease_bound = False
    try:
        witness = station_lease(p)
        lease = witness[0]
        lease_bound = (all(cfg[k]==lease[k] for k in ("station_mac","dhcp_server","bssid"))
                       and all(ipaddress.IPv4Address(ip) in ipaddress.IPv4Network(cfg["approved_lan"])
                               for ip in lease["observed_addresses"]))
        cfg = dict(cfg,**lease)
        assoc = lease_bound and association(p,cfg,r,case,witness)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        pass
    stats = inspect_export(p/"hotspot.pcapng",cfg,m["port"])
    checks = dimensions(stats,dict(cfg,association_verified=assoc,attribution_verified=lease_bound,
                        direction_verified=interface and bool(stats.get("arp") and stats.get("dhcp_tx")
                                                              and stats.get("dhcp_rx"))),r,1)
    peer_ok = (peer["result"]["status"]=="completed" and r["peer"] in
               (["ready","accept","validated","request","echo",end,"terminal"] for end in ("eof","reset"))
               and len(peer["addresses"])==1 and peer["addresses"][0] in cfg.get("observed_addresses",[])
               and peer["events"][0][1] <= r["boot"])
    result_rows = [a for _,s,_,a,_ in stages if s==22]
    echo = "INCONCLUSIVE"
    if result_rows == [0] and result and result["status"]=="PASS" and result["rc"]==0 and peer_ok:
        echo = "PASS"
    elif result_rows and result_rows[0] != 0:
        echo = "FAIL"
    save(p/"analysis.json", dict(case=case, exchange=echo,device=result,events=events,stages=stages,
         observation=observed,dimensions=checks,peer_validated=peer_ok,peer_result=peer["result"],
         packets=timeline,stats=stats,tail_seconds=r["recorder_clocks"]["tail"][1]-r["recorder_clocks"]["terminal"][1],
         recovery=read(p/"recovery.json")))

if __name__=="__main__":
    analyze(Path(sys.argv[1]),sys.argv[2])
