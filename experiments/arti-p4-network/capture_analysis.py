"""Analyze a private capture with tshark -n. Output only role counts and scoped verdicts."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import ipaddress
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import threading

FIELDS = """frame.time_epoch frame.len frame.cap_len frame.protocols frame.drop_count
eth.src eth.dst wlan.sa wlan.da wlan.bssid wlan.fc.type wlan.fc.subtype wlan.fc.protected
ip.src ip.dst ip.flags.mf ip.frag_offset ipv6.src ipv6.dst udp.srcport udp.dstport
tcp.srcport tcp.dstport tcp.flags.syn tcp.flags.ack tcp.seq_raw
arp.opcode arp.src.hw_mac arp.src.proto_ipv4 arp.dst.proto_ipv4 dhcp.hw.mac_addr
dhcp.option.dhcp dhcp.ip.client dhcp.option.dhcp_server_id eapol.type""".split()

def decoder():
    # Keep every packet. The egress policy uses link and network headers and
    # DHCP. Encrypted application payload needs no heuristic dissector.
    tshark = shutil.which("tshark") or "C:/Program Files/Wireshark/tshark.exe"
    return [tshark, "-n", "--disable-all-protocols", "--enable-protocol",
            "eth,ethertype,vlan,radiotap,wlan,llc,arp,eapol,ip,ipv6,tcp,udp,dhcp"]



def metadata(data):
    if data[:4] != b"\x0a\x0d\x0d\x0a":
        endian = {b"\xd4\xc3\xb2\xa1":"<", b"\xa1\xb2\xc3\xd4":">",
                  b"\x4d\x3c\xb2\xa1":"<", b"\xa1\xb2\x3c\x4d":">"}.get(data[:4])
        if not endian or len(data) < 24:
            raise ValueError("unrecognized capture")
        snap, link = struct.unpack_from(endian+"II",data,16)
        return "pcap", [link], False, [snap], 0
    links, snaps = [], []
    filtered = False
    interface_drops = 0
    offset = 0
    while offset < len(data):
        if data[offset:offset+4] == b"\x0a\x0d\x0d\x0a":
            endian = {b"\x4d\x3c\x2b\x1a":"<", b"\x1a\x2b\x3c\x4d":">"}[data[offset+8:offset+12]]
        kind, length = struct.unpack_from(endian+"II",data,offset)
        end = offset + length
        if length < 12 or length % 4 or end > len(data) or struct.unpack_from(endian+"I",data,end-4)[0] != length:
            raise ValueError("incomplete pcapng block")
        if kind == 1:
            link, _, snap = struct.unpack_from(endian+"HHI", data, offset+8)
            links.append(link)
            snaps.append(snap)
        if kind in (1,5):
            pos = offset + (16 if kind == 1 else 20)
            while pos < end-4:
                opt, n = struct.unpack_from(endian+"HH", data, pos)
                if kind == 5 and opt in (5,7):
                    if n != 8:
                        raise ValueError("invalid interface drop counter")
                    interface_drops = max(interface_drops, struct.unpack_from(endian+"Q",data,pos+4)[0])
                pos += 4 + ((n+3)//4)*4
                if pos > end-4:
                    raise ValueError("truncated capture option")
                filtered |= kind == 1 and opt == 11
                if opt == 0:
                    break
        offset = end
    return "pcapng", links, filtered, snaps, interface_drops


def inspect_export(path, cfg, port=None):
    if path.stat().st_size > 512*1024*1024:
        raise ValueError("export exceeds the bounded import size")
    data = path.read_bytes()
    fmt, links, filtered, snaps, interface_drops = metadata(data)
    cmd = decoder() + ["-o","tcp.desegment_tcp_streams:FALSE","-r",str(path),"-T","fields","-E","occurrence=a"]
    for field in FIELDS:
        cmd.extend(["-e",field])
    proc = subprocess.Popen(cmd,stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    counts = Counter(mapped=0, encrypted=0, truncated=0, decode_errors=0, drops=interface_drops)
    boards = set(cfg.get("observed_addresses") or [cfg["board"]])
    mac, bssid = (cfg["station_mac"] or "").lower(), cfg["bssid"].lower()
    host = cfg["host"]
    lan = ipaddress.IPv4Network(cfg["approved_lan"])
    sessions, replies, forward, reverse = set(), set(), set(), set()
    first = last = None
    watchdog = threading.Timer(180, proc.kill)
    watchdog.start()
    stream = io.TextIOWrapper(proc.stdout, encoding="utf-8")
    try:
        for values in csv.reader(stream,delimiter="\t"):
            f = dict(zip(FIELDS, values, strict=True))
            for key in ("tcp.flags.syn","tcp.flags.ack","wlan.fc.protected","ip.flags.mf"):
                f[key] = {"True":"1","False":"0"}.get(f[key], f[key])
            t = float(f["frame.time_epoch"])
            if math.isfinite(t):
                first = t if first is None else first
                if last is not None and t < last:
                    counts["decode_errors"] += 1
                last = t
            else:
                counts["decode_errors"] += 1
            counts["frames"] += 1
            counts["truncated"] += f["frame.len"] != f["frame.cap_len"]
            counts["drops"] += int(f["frame.drop_count"] or 0)
            prot = set(f["frame.protocols"].split(":"))
            counts["decode_errors"] += "_ws.malformed" in prot
            src, dst = f["wlan.sa"] or f["eth.src"], f["wlan.da"] or f["eth.dst"]
            out = bool(mac) and src == mac
            if not mac or (not out and dst != mac and f["dhcp.hw.mac_addr"] != mac):
                if f["ip.src"] in boards:
                    counts["mapping_conflicts"] += 1
                continue
            counts["mapped"] += 1
            expected_association = not f["wlan.bssid"] or f["wlan.bssid"] == bssid
            if not expected_association:
                counts["mapping_conflicts"] += 1
            if f["wlan.fc.type"] == "0":
                counts["association"] += int(f["wlan.fc.subtype"] in ("0","1","2","3"))
                continue
            if f["wlan.fc.type"] == "1":
                continue
            if f["wlan.fc.protected"] == "1" and not prot & {"ip","ipv6","arp","eapol"}:
                counts["encrypted"] += 1
                continue
            if "eapol" in prot and {src,dst} == {bssid,mac}:
                counts["eapol"] += 1
                continue
            if ("arp" in prot and f["arp.opcode"] in ("1","2") and
                    (not out or f["arp.src.hw_mac"] == mac and f["arp.src.proto_ipv4"] in (boards | {"0.0.0.0"}))
                    and ipaddress.IPv4Address(f["arp.dst.proto_ipv4"]) in lan):
                counts["arp"] += 1
                continue
            if (f["dhcp.hw.mac_addr"] == mac and
                (out and (f["udp.srcport"],f["udp.dstport"]) == ("68","67") and
                 f["dhcp.option.dhcp"] in ("1","3") and f["ip.src"] in (boards | {"0.0.0.0"}) and
                 f["ip.dst"] in ("255.255.255.255",cfg["dhcp_server"]) or
                 not out and (f["udp.srcport"],f["udp.dstport"]) == ("67","68") and
                 f["dhcp.option.dhcp"] in ("2","5") and f["ip.src"] == cfg["dhcp_server"])):
                counts["dhcp_tx" if out else "dhcp_rx"] += 1
                continue
            if (out and f["dhcp.hw.mac_addr"] == mac and f["dhcp.option.dhcp"] == "7"
                    and (f["udp.srcport"],f["udp.dstport"]) == ("68","67")
                    and f["ip.src"] in boards and f["dhcp.ip.client"] == f["ip.src"]
                    and f["ip.dst"] == f["dhcp.option.dhcp_server_id"] == cfg["dhcp_server"]):
                counts["dhcp_release"] += 1
                continue
            if (None in boards and out and ("arp" in prot or
                    (f["dhcp.hw.mac_addr"] == mac and f["udp.dstport"] == "67"))):
                counts["unresolved_source"] += 1
                continue
            if (f["ip.flags.mf"] == "1" or int(f["ip.frag_offset"] or 0) != 0 or
                    any("," in f[k] for k in ("ip.src","ipv6.src","tcp.srcport"))):
                counts["decode_errors"] += 1
                continue
            if not out:
                if f["ip.src"] == host and f["ip.dst"] in boards and f["tcp.srcport"] == str(port):
                    reverse.add((f["ip.dst"],f["tcp.dstport"]))
                    if f["tcp.flags.syn"] == f["tcp.flags.ack"] == "1":
                        replies.add((f["ip.dst"],f["tcp.dstport"]))
                continue
            if (None in boards and f["ip.dst"] == host and f["tcp.dstport"] == str(port)):
                counts["unresolved_source"] += 1
                continue
            if (f["ip.src"] in boards and f["ip.dst"] == host and f["tcp.dstport"] == str(port)
                    and not f["ipv6.src"] and not f["udp.srcport"]):
                forward.add((f["ip.src"],f["tcp.srcport"]))
                if f["tcp.flags.syn"] == "1" and f["tcp.flags.ack"] == "0":
                    sessions.add(((f["ip.src"],f["tcp.srcport"]),f["tcp.seq_raw"]))
            else:
                category = next((p for p in ("mdns","llmnr","nbns","dns","ntp","ipv6","udp","tcp") if p in prot),"other")
                ports = {"53":"dns", "5353":"mdns", "5355":"llmnr", "137":"nbns", "123":"ntp"}
                category = ports.get(f["udp.dstport"] or f["tcp.dstport"], category)
                counts["unexpected_" + category] += 1
                if expected_association and "_ws.malformed" not in prot:
                    counts["attributed_violations"] += 1
        if proc.wait(timeout=15):
            raise ValueError("capture decoder rejected export")
    finally:
        watchdog.cancel()
        watchdog.join()
        stream.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    return dict(counts, format=fmt, link_types=links, snaplen=snaps, filtered=bool(filtered),
                sessions=len(sessions), flows_complete={p for p,_ in sessions} == forward == reverse == replies,
                first_packet=first, last_packet=last, duration_s=round((last-first) if first is not None else 0,3),
                sha256=hashlib.sha256(data).hexdigest())


# Packet clocks may be quantized to microseconds. A 1 ms allowance at
# process launch/shutdown covers that rounding and the paired host samples.
PACKET_TOLERANCE = .001
CLOCK_DRIFT = .050

def recorder_interval(stats, receipt):
    if receipt.get("terminal_basis") != "device-result":
        return False
    phases = ("recorder_start","ready","boot","terminal","tail","recorder_stopped")
    clocks = receipt.get("recorder_clocks", {})
    if not isinstance(clocks, dict):
        return False
    pairs = [clocks.get(k) for k in phases]
    def finite(x):
        return type(x) in (int,float) and math.isfinite(x)
    if any(not isinstance(p,(list,tuple)) or len(p)!=2 or not all(map(finite,p)) for p in pairs):
        return False
    wall, mono = zip(*pairs)
    if list(wall) != sorted(wall) or list(mono) != sorted(mono):
        return False
    if mono[3] <= mono[2] or mono[4]-mono[3] < 5-PACKET_TOLERANCE:
        return False
    if any(abs((w-wall[0])-(m-mono[0])) > CLOCK_DRIFT for w,m in pairs):
        return False
    if list(wall[1:5]) != [receipt.get(k) for k in ("capture_ready","boot","terminal","stopped")]:
        return False
    lifetime = receipt.get("process_wall")
    if not isinstance(lifetime,(list,tuple)) or len(lifetime) != 2 or not all(map(finite,lifetime)):
        return False
    creation, exit_time = lifetime
    if not (wall[0]-PACKET_TOLERANCE <= creation <= wall[1]+PACKET_TOLERANCE
            and wall[4]-PACKET_TOLERANCE <= exit_time <= wall[5]+PACKET_TOLERANCE):
        return False
    first, last = stats.get("first_packet"), stats.get("last_packet")
    return (finite(first) and finite(last)
            and creation-PACKET_TOLERANCE <= first <= last <= exit_time+PACKET_TOLERANCE)

def dimensions(stats, cfg, receipt, expected):
    association_ok = cfg.get("association_verified") is True
    interval = recorder_interval(stats,receipt)
    recording_ok = (interval and cfg.get("unfiltered") is True and receipt.get("continuous") is True
                    and type(receipt.get("drops")) is int and receipt["drops"] == 0
                    and not any(stats.get(x) for x in ("drops","filtered","encrypted","truncated","decode_errors"))
                    and bool(stats["link_types"]) and set(stats["link_types"]) <= {1,105,127}
                    and bool(stats["snaplen"]) and all(s == 0 or s >= 65535 for s in stats["snaplen"]))
    covered = (recording_ok and association_ok and cfg.get("direction_verified") is True
               and cfg.get("boundary") in ("serving-ap-decrypted-station","windows-hotspot-pre-ics")
               and not stats.get("unresolved_source") and not stats.get("mapping_conflicts") and stats.get("dhcp_tx") and stats.get("dhcp_rx")
               and stats["mapped"] and stats["flows_complete"])
    prohibited = sum(v for k,v in stats.items() if k.startswith("unexpected_"))
    attributable = bool(cfg.get("station_mac")) and cfg.get("attribution_verified",True)
    excess = stats["sessions"] > expected
    policy = "INCONCLUSIVE"
    if attributable and (stats.get("attributed_violations",0) or excess):
        policy = "FAIL"
    elif covered and attributable and not prohibited and not excess:
        policy = "PASS"
    accounted = "EXCESS" if excess else "MATCH" if stats["sessions"] == expected else "FEWER"
    accepts = receipt["peer"].count("accept")
    return dict(recording="PASS" if recording_ok else "INCONCLUSIVE", interval_bound=interval,
                association="PASS" if association_ok else "INCONCLUSIVE",
                coverage="PASS" if covered else "INCONCLUSIVE", policy=policy,
                prohibited_observations=prohibited, admissions=accounted, observed=stats["sessions"],
                reserved=expected, accepts=accepts, peer_corroboration="MATCH" if accepts == stats["sessions"] else "MISMATCH")

def verdict(stats,cfg,receipt,expected):
    return dimensions(stats,cfg,receipt,expected)["policy"]

def analyze(root, case, cfg, matched):
    from local_campaign import LIMITS, artifacts, encoded, ledger, sha, endpoint
    hotspot = cfg.get("capture_mode") == "hotspot"
    folder = (root / "hotspot" if hotspot else root) / case
    manifest = json.loads((folder/"manifest.json").read_bytes())
    receipt = json.loads((folder/"receipt.json").read_bytes())
    digest = sha(encoded(manifest))
    with ledger(root, read_only=True) as db:
        reservation = db.execute("SELECT digest,legs FROM cases WHERE name=?", (case,)).fetchone()
        campaign = db.execute("SELECT id FROM campaign").fetchone()[0]
    endpoint(cfg, inspect=False)
    if (reservation != (digest,LIMITS[case]) or manifest["campaign"] != campaign or
            manifest["case"] != case or receipt["case"] != case or
            manifest["inventory_sha256"] != sha(encoded(cfg)) or manifest["artifacts"] != artifacts(matched,case,candidate=manifest.get("stress_revision")=="060") or
            receipt["manifest_sha256"] != digest or receipt["uart_sha256"] != sha((folder/"device.uart").read_bytes())):
        raise ValueError("unmatched case, artifact or station binding")
    if manifest["endpoint"] != cfg["host"] or manifest["board"] != cfg["board"]:
        raise ValueError("unmatched station or endpoint")
    from channel_fixture import complete_events
    from replay import validate
    raw = (folder/"device.uart").read_bytes()
    try:
        validate(matched, raw, case)
        device = "PASS"
    except ValueError:
        device = "FAIL"
    try:
        peer_bytes = (folder/"peer.json").read_bytes()
        peer = json.loads(peer_bytes)
        if "recorder_clocks" in receipt and receipt.get("peer_sha256") != sha(peer_bytes):
            raise ValueError("unmatched final peer observations")
        complete = (peer["events"] == receipt["peer"] and not peer["errors"]
                    and complete_events(case,peer["events"],manifest.get("stress_revision")=="060"))
        peer_status = "PASS" if complete else "FAIL"
    except (OSError,ValueError,KeyError):
        peer_status = "INCONCLUSIVE"
    app = dict(device_replay=device, peer_protocol=peer_status,
               application="FAIL" if "FAIL" in (device,peer_status) else peer_status)
    def unavailable(reason):
        return dict(verdict="INCONCLUSIVE",reason=reason,dimensions=dict(app,
            recording="INCONCLUSIVE",association="INCONCLUSIVE",coverage="INCONCLUSIVE",
            policy="INCONCLUSIVE",admissions="UNKNOWN",peer_corroboration="UNKNOWN"))
    capture = folder / ("hotspot.pcapng" if hotspot else "ap.pcap")
    if not capture.is_file():
        return unavailable("missing ingress export")
    if capture.stat().st_size > 512*1024*1024:
        return unavailable("export exceeds bounded import size")
    with capture.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != receipt["capture_sha256"]:
            raise ValueError("unmatched capture")
    lease_bound = False
    peer_bound = False
    if hotspot:
        from hotspot_evidence import station_lease
        try:
            observation = station_lease(folder)
            lease, _, _ = observation
        except (ValueError, KeyError, OSError, subprocess.SubprocessError):
            observation = None
            lease_bound = False
        else:
            addresses = lease["observed_addresses"]
            lease_bound = (lease["dhcp_server"] == cfg["host"] and lease["bssid"] == cfg["bssid"]
                           and cfg.get("station_mac") in (None, lease["station_mac"])
                           and (cfg["board"] is None or addresses == [cfg["board"]])
                           and all(ipaddress.IPv4Address(addr) in ipaddress.IPv4Network(cfg["approved_lan"])
                                   for addr in addresses)
                           )
            peer_bound = (set(receipt.get("accepted_addresses", [])) <= set(addresses)
                          and (cfg.get("lease_policy") != "observed-station" or
                               len(receipt.get("accepted_addresses", [])) == receipt["peer"].count("accept")))
            known_station = cfg.get("station_mac")
            attribution = known_station == lease["station_mac"] or (known_station is None
                and observation[1] == {lease["station_mac"]} and lease["dhcp_server"] == cfg["host"])
            cfg = dict(cfg, **lease, attribution_verified=attribution)
    try:
        stats = inspect_export(capture,cfg,manifest["port"])
    except (ValueError, KeyError, OSError, struct.error, subprocess.SubprocessError):
        return unavailable("incomplete or undecodable export")
    if stats["sha256"] != receipt["capture_sha256"]:
        raise ValueError("unmatched capture")
    # Reassociation can change the capture boundary. Review the AP's association
    # export for every station generation, including the replacement leg.
    if hotspot:
        from hotspot_evidence import association
        bound = lease_bound and association(folder, cfg, receipt, case, observation)
        good_direction = bool(stats.get("arp") and stats.get("dhcp_tx") and stats.get("dhcp_rx"))
        checks = dimensions(stats,dict(cfg,association_verified=bound,direction_verified=good_direction),
                            receipt,LIMITS[case])
        checks.update(app)
        if checks["peer_corroboration"] == "MATCH" and not peer_bound:
            checks["peer_corroboration"] = "INCONCLUSIVE"
        if case == "identity" and checks["application"] == "PASS":
            milestones = [row["phase"] for row in peer.get("timings",[]) if row["role"] == "link"]
            if not (lease_bound and peer_bound and cfg.get("lease_policy") == "observed-station"
                    and milestones == ["accept","validated","tls-ready","certificates-offered"]):
                checks["application"] = "INCONCLUSIVE"
        return dict(stats, dimensions=checks, verdict=checks["policy"])
    witness_file = folder / "association.json"
    if witness_file.is_file():
        witness = json.loads(witness_file.read_bytes())
        count = 2 if case.endswith("-loss") else 1
        epochs = witness.get("epochs", [])
        bound = (witness.get("capture_sha256") == stats["sha256"] and
                 witness.get("manifest_sha256") == digest and len(epochs) == count and
                 all(isinstance(epoch, dict) and epoch.get("station_mac") == cfg["station_mac"]
                     and epoch.get("bssid") == cfg["bssid"] and epoch.get("bidirectional") is True
                     for epoch in epochs))
    else:
        bound = False
    checks = dimensions(stats,dict(cfg,association_verified=bound),receipt,LIMITS[case])
    checks.update(app)
    return dict(stats,dimensions=checks,verdict=checks["policy"])

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("case")
    p.add_argument("inventory",type=Path)
    p.add_argument("matched",type=Path)
    a = p.parse_args()
    print(json.dumps(analyze(a.root.resolve(),a.case,json.loads(a.inventory.read_bytes()),a.matched),indent=2))
