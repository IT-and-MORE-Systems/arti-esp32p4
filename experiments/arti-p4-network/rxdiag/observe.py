"""Decode the fixed, receive-only SG64 grammar. Missing evidence stays explicit."""
import re
from pathlib import Path
import sys
import json

ROW=re.compile(rb"SG64 (\d{1,3}) (\d{1,2}) (\d{1,12}) (-?\d{1,10}) (-?\d{1,10})")
END=re.compile(rb"SG64 END (\d{1,3}) (\d{1,10})")

def receive(raw):
    """Allowlisted receive filter for a separately authorized UART runner."""
    if ROW.fullmatch(raw) or END.fullmatch(raw):
        return raw.decode("ascii")
    if re.fullmatch(rb'SG27 \{"event":"rx68_(requested|initial_rc|initial_mode|set_rc|check_rc|check_mode|exchange_rc|probe_rc|retired|restore_set_rc|restore_get_rc|restore_mode|restore)","value":-?[0-9]{1,10}\}',raw):
        return raw.decode("ascii")
    if re.fullmatch(rb'SG27 \{"event":"rx_ps_(known|rc|mode)","value":[0-9]{1,3}\}',raw):
        return raw.decode("ascii")
    parent=str(Path(__file__).resolve().parents[1])
    if parent not in sys.path:
        sys.path.insert(0,parent)
    from local_campaign import receive as ordinary
    return ordinary(raw)

def decode(raw,profile):
    rows=[]
    terminal=None
    for line in raw.splitlines():
        if not line.startswith(b"SG64 "):continue
        if terminal is not None:raise ValueError("trailing observation")
        if m:=END.fullmatch(line):
            terminal=tuple(map(int,m.groups()));continue
        m=ROW.fullmatch(line)
        if not m:raise ValueError("invalid observer row")
        slot,stage,t,a,b=map(int,m.groups())
        if not 1<=stage<=27 or not 0<=slot<192 or rows and slot<=rows[-1][0]:
            raise ValueError("invalid observation slot or stage")
        rows.append((slot,stage,t,a,b))
    def times(stage,predicate):
        return [t for _,s,t,a,b in rows if s==stage and predicate(a,b)]
    any_value=lambda a,b:True
    one=lambda a,b:a==1
    points=[
        ("arm",1,any_value),("tuple",2,any_value),
        ("SDIO byte",26,lambda a,b:a==1 and b==1),
        ("negotiated Hosted checksum mode",25,lambda a,b:a in (0,1) and b==1),
        ("netif byte",27,lambda a,b:a==1 and b==1),
        ("netif up",10,lambda a,b:a==1 and b==1),("pbuf",11,lambda a,b:a==1 and b==1),
        ("TCP header",13,lambda a,b:b==1),("TCP checksum",14,lambda a,b:a==1 and b==1),
        ("TCP length",15,lambda a,b:a>=20 and b==1),("active PCB",16,lambda a,b:a>=0 and b==1),
        ("in-window",17,lambda a,b:a==1 and b>0),("accepted byte",18,lambda a,b:a==1 and b==1),
        ("native byte",19,one),
    ]
    if profile=="rx-rust":points.append(("adapter enqueue",20,one))
    elif profile not in ("rx-c","ps-min","ps-none"):raise ValueError("unknown probe")
    points.extend([("consumer byte",21,one),("successful probe",22,lambda a,b:a==0)])
    missing=[];previous=-1
    for name,stage,predicate in points:
        stamps=times(stage,predicate)
        if not stamps:missing.append(name)
        elif max(stamps)<previous:missing.append(name+" out of order")
        else:previous=min(t for t in stamps if t>=previous)
    # Queue and input returns may be recorded after a downstream worker has
    # already consumed the packet. Require the byte-specific return separately.
    required=[("Hosted queue",4,lambda a,b:a==0 and b==1),
              ("callback return",6,lambda a,b:a==0 and b==1),
              ("TCP/IP enqueue",12,lambda a,b:a==0 and b==1)]
    missing.extend(label for label,stage,check in required if not times(stage,check))
    if terminal!=(len(rows),0) or [r[0] for r in rows]!=list(range(len(rows))):
        missing.append("incomplete or overflowed summary")
    failures=[]
    reasons={5:"Hosted payload copy allocation",24:"Hosted callback unavailable"}
    for _,stage,t,a,b in rows:
        reason=reasons.get(stage)
        if b==1 and stage in (4,6,12) and a!=0:
            reason={4:"Hosted queue",6:"Hosted callback",12:"TCP/IP input enqueue"}[stage]
        elif b==1 and stage in (10,11,14) and a==0:
            reason={10:"netif down",11:"pbuf allocation",14:"TCP checksum"}[stage]
        elif stage==15 and a<0:reason="TCP header length"
        elif stage==16 and a<0:reason="no active PCB"
        elif stage==17 and a<0:reason="outside receive window"
        elif stage==19 and a==-2:reason="native receive error"
        elif stage==9 and a==7:reason="matched frame skipped on Hosted pool exhaustion"
        if reason:failures.append(dict(stage=reason,elapsed_us=t))
    return dict(observation="GAP" if missing else "COMPLETE",missing=missing,
                explicit_findings=failures,
                recorded=len(rows),lost=terminal[1] if terminal else None)

if __name__=="__main__":
    print(json.dumps(decode(Path(sys.argv[2]).read_bytes(),sys.argv[1]),indent=2))
