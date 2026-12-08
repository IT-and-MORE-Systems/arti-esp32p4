"""Reconstruct the original fixture flows without exporting identifiers or payload."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
from capture_analysis import decoder

def digest(data):
    return hashlib.sha256(data).hexdigest()

def analyze(root):
    public = json.loads((HERE/"review-062/manifest.json").read_bytes())
    result = {}
    with zipfile.ZipFile(HERE/"review-062/executed-host-sources.zip") as archive:
        for name, metadata in public["host_files"].items():
            member = (HERE/name).resolve().relative_to(HERE.parent).as_posix()
            assert digest(archive.read(member)) == metadata["sha256"]
    for case in ("held","linger","channel-loss"):
        p=root/"hotspot"/case
        read=lambda n: json.loads((p/n).read_bytes())
        m,t,peer=read("manifest.json"),read("receipt.json"),read("peer.json")
        assert digest((p/"receipt.json").read_bytes())==public["cases"][case]["receipt_sha256"]
        for file,key in (("manifest.json","manifest_sha256"),("device.uart","uart_sha256"),
                         ("peer.json","peer_sha256"),("hotspot.pcapng","capture_sha256")):
            assert digest((p/file).read_bytes())==t[key]
        assert all(m["host_sources"][k]==v["sha256"] for k,v in public["host_files"].items())
        cfg=json.loads((root/"hotspot/app.json").read_bytes())
        fields="eth.src eth.dst frame.time_epoch tcp.stream tcp.srcport tcp.seq tcp.ack tcp.len tcp.flags tcp.window_size_value tcp.window_size tcp.analysis.retransmission tcp.analysis.fast_retransmission tcp.analysis.spurious_retransmission".split()
        cmd=decoder()+["-o","tcp.relative_sequence_numbers:TRUE","-o","tcp.analyze_sequence_numbers:TRUE",
                       "-o","tcp.check_checksum:FALSE","-r",str(p/"hotspot.pcapng"),"-Y",f'tcp.port=={m["port"]}',"-T","fields"]
        for field in fields:cmd+=["-e",field]
        if case!="channel-loss":cmd+=["-e","tcp.payload"]
        flows={}
        seen={}
        controls=set()
        for line in subprocess.check_output(cmd,stderr=subprocess.DEVNULL).decode().splitlines():
            smac,dmac,ts,stream,src,seq,ack,n,flags,raw,window,*retx=line.split("\t")
            marker=None
            if case!="channel-loss":
                payload=retx.pop()
                if int(n):
                    if int(n)!=1 or payload.lower()!="50":raise ValueError("unexpected preparation data")
                    marker="echo" if int(src)==m["port"] else "request"
            sender="peer" if int(src)==m["port"] else "board"
            expected=(cfg["bssid"],m["station_mac"]) if sender=="peer" else (m["station_mac"],cfg["bssid"])
            if (smac,dmac)!=expected:raise ValueError("unexpected link role")
            key=(stream,sender)
            start=int(seq); end=start+int(n)
            intervals=seen.setdefault(key,[])
            overlap=sum(max(0,min(end,b)-max(start,a)) for a,b in intervals)
            if int(n):
                merged=[]
                for a,b in sorted(intervals+[(start,end)]):
                    if merged and merged[-1][1]>=a:merged[-1]=(merged[-1][0],max(merged[-1][1],b))
                    else:merged.append((a,b))
                seen[key]=merged
            control_bits=int(flags,16)&3
            control=(key,start+int(n),control_bits)
            repeated_control=bool(control_bits and control in controls)
            if control_bits:controls.add(control)
            first,rows=flows.setdefault(stream,(Decimal(ts),[]))
            rows.append(dict(ms=float((Decimal(ts)-first)*1000),sender="peer" if int(src)==m["port"] else "board",
                seq=int(seq),ack=int(ack),length=int(n),flags=int(flags,16),window_field=int(raw),
                window_bytes=int(window),analyzer_retransmission=any(retx),repeated_data_bytes=overlap,
                repeated_syn_or_fin=repeated_control,preparation_marker=marker))
        assert len(flows)==(2 if case=="channel-loss" else 1)
        result[case]=[dict(role=role,rows=v[1]) for role,v in zip(
            ("original","replacement") if case=="channel-loss" else ("preparation",),flows.values(),strict=True)]
    return result

if __name__=="__main__":
    result=analyze(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
