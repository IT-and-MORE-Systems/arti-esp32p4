"""Read the preserved #059 evidence. Emit only opaque case and packet roles."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0,str(EXP))
from capture_analysis import analyze, decoder
from local_campaign import encoded, sha


def flow_timeline(folder, port):
    fields = ("frame.time_epoch tcp.stream tcp.srcport tcp.dstport tcp.flags tcp.seq tcp.ack "
              "tcp.len tcp.analysis.retransmission tcp.analysis.fast_retransmission "
              "tcp.analysis.spurious_retransmission tcp.payload").split()
    cmd = decoder() + ["-r",str(folder/"hotspot.pcapng"),"-Y","tcp","-T","fields"]
    for field in fields:
        cmd.extend(["-e",field])
    rows = []
    roles = {}
    base = None
    for line in subprocess.check_output(cmd,stderr=subprocess.DEVNULL,timeout=60).decode().splitlines():
        stamp,stream,sp,dp,flags,seq,ack,length,ret,fast,spur,data = line.split("\t")
        if str(port) not in (sp,dp):
            continue
        t = Decimal(stamp)
        base = t if base is None else base
        role = roles.setdefault(stream, "stressed" if not roles else "unrelated")
        if len(roles)>2:
            raise ValueError("unexpected additional flow")
        mask = int(flags,16)
        row = dict(ms=float((t-base)*1000),flow=role,direction="board" if dp==str(port) else "peer",
                   flags=" ".join(name for bit,name in ((2,"SYN"),(16,"ACK"),(8,"PSH"),(1,"FIN"),(4,"RST"))
                                  if mask & bit),seq=int(seq),ack=int(ack),length=int(length),
                   retransmission=bool(ret or fast or spur))
        if role=="unrelated" and data:
            row["matches_echo_byte"] = data=="78"
        rows.append(row)
    return rows


def review(root):
    original=json.loads((EXP/"review-058-hotspot/manifest.json").read_bytes())
    version={name:sha((EXP/name).read_bytes().replace(b"\r\n",b"\n")) for name in
             ("capture_analysis.py","hotspot_evidence.py","replay.py","local_campaign.py","channel_fixture.py",
              "review-060/reanalyze.py")}
    result=dict(validator_sha256=sha(encoded(version)),validator_sources=version,cases={})
    timelines={}
    for case,old in original.items():
        folder=root/"hotspot"/case
        credentials_free_inventory = ("cold.json" if case=="cold" else
                                      "first-lease.json" if case in ("identity","positive") else "app.json")
        cfg=json.loads((folder.parent/credentials_free_inventory).read_bytes())
        matched=folder.parent/"matched"/(case if case in ("held","linger") else "channel")
        stats=analyze(root,case,cfg,matched)
        if stats["sha256"] != old["capture"]["sha256"] or sha((folder/"device.uart").read_bytes())!=old["uart_sha256"]:
            raise ValueError("historical evidence mismatch")
        result["cases"][case]=dict(analysis=stats["dimensions"],original_verdict=old["capture"]["verdict"],
                                  capture_sha256=stats["sha256"],receipt_sha256=sha((folder/"receipt.json").read_bytes()),
                                  packet_span_s=stats["duration_s"],frames=stats["frames"])
        if case in ("held","linger"):
            port=json.loads((folder/"manifest.json").read_bytes())["port"]
            timelines[case]=flow_timeline(folder,port)
    return result,timelines


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_campaign",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    result,timelines=review(args.private_campaign.resolve())
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/"059-reanalysis.json").write_bytes(encoded(result))
    (args.output/"059-flow-timelines.json").write_bytes(encoded(timelines))
