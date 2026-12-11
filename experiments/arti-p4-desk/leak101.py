"""#101 (LAB ONLY): the board's traffic as an outside capture saw it, counts only.

  python -B leak101.py CAPTURE.pcap HOSTS.json RELAYS.txt [START END]

HOSTS.json (private): {"board_ip": ..., "board_mac": ...}. RELAYS.txt (private,
host-warm P4TOR_RELAY_ADDRS): "consensus IP:PORT" and "fallback IP:PORT" lines.
START, END: Unix seconds; packets outside are counted apart (not classified).

Categories (packets, and for TCP the connections the board opened):
  tcp_relay       TCP between the board and an address:port of a relay in the
                  verified consensus or the built-in fallback list
  tcp_other       any other TCP to or from the board (must be explained)
  dns             UDP or TCP port 53, DoT 853 (must be 0)
  ntp             UDP 123
  udp_other       other UDP to or from the board, DHCP excepted
  dhcp            UDP 67/68
  arp             ARP that names the board (as sender or target)
  ipv6_*          anything IPv6 from or to the board (RA, RS, NS, NA, MLD, other)
  mcast_bcast_*   IPv4 multicast or broadcast from the board (mDNS, LLMNR, SSDP,
                  NetBIOS, IGMP, other)
  unclassified    everything else, listed one by one by protocol and port only

The output names no address: relays are counted as a number of distinct
relays. Standard library only (pcap and pcapng with Ethernet frames).
"""
import ipaddress
import json
import struct
import sys
from collections import Counter


def frames(path):
    """(timestamp seconds, frame bytes) from a pcap or pcapng file (Ethernet)."""
    data = open(path, "rb").read()
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"):
        le = magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1")
        nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
        e = "<" if le else ">"
        linktype = struct.unpack(e + "I", data[20:24])[0]
        if linktype != 1:
            raise SystemExit(f"link type {linktype} not Ethernet")
        off = 24
        while off + 16 <= len(data):
            sec, frac, incl, _ = struct.unpack(e + "IIII", data[off:off + 16])
            off += 16
            yield sec + frac / (1e9 if nano else 1e6), data[off:off + incl]
            off += incl
        return
    if magic == b"\x0a\x0d\x0d\x0a":
        off = 0
        e = "<"
        tsres = 1e-6
        while off + 12 <= len(data):
            btype, blen = struct.unpack(e + "II", data[off:off + 8])
            if btype == 0x0A0D0D0A:
                e = "<" if data[off + 8:off + 12] == b"\x4d\x3c\x2b\x1a" else ">"
                btype, blen = struct.unpack(e + "II", data[off:off + 8])
            elif btype == 6:
                _, hi, lo, cap = struct.unpack(e + "IIII", data[off + 8:off + 24])
                yield ((hi << 32) | lo) * tsres, data[off + 28:off + 28 + cap]
            off += blen
        return
    raise SystemExit("not a pcap or pcapng file")


def main():
    pcap, hosts_path, relays_path = sys.argv[1:4]
    start = float(sys.argv[4]) if len(sys.argv) > 4 else None
    end = float(sys.argv[5]) if len(sys.argv) > 5 else None
    hosts = json.load(open(hosts_path))
    board = ipaddress.ip_address(hosts["board_ip"])
    mac = bytes.fromhex(hosts["board_mac"].replace(":", "").replace("-", "")) if hosts.get("board_mac") else None
    relay_ap, relay_ip = set(), set()
    for line in open(relays_path):
        parts = line.split()
        if len(parts) != 2:
            continue
        host, _, port = parts[1].rpartition(":")
        host = host.strip("[]")
        relay_ap.add((host, int(port)))
        relay_ip.add(host)

    c = Counter()
    tcp_syn_relay, tcp_syn_other = set(), set()
    relays_seen = set()
    unclassified = Counter()
    other_tcp = Counter()
    udp_other = Counter()
    span = [None, None]
    for ts, f in frames(pcap):
        if (start and ts < start) or (end and ts > end):
            c["outside_window"] += 1
            continue
        span[0] = ts if span[0] is None else min(span[0], ts)
        span[1] = ts if span[1] is None else max(span[1], ts)
        c["frames"] += 1
        if len(f) < 14:
            unclassified["short frame"] += 1
            continue
        dst_mac, src_mac = f[0:6], f[6:12]
        et = struct.unpack(">H", f[12:14])[0]
        p = f[14:]
        if et == 0x8100 and len(p) >= 4:
            et = struct.unpack(">H", p[2:4])[0]
            p = p[4:]
        from_board_mac = mac is not None and src_mac == mac
        if et == 0x0806:
            if len(p) >= 28:
                spa, tpa = ipaddress.ip_address(p[14:18]), ipaddress.ip_address(p[24:28])
                if board in (spa, tpa) or from_board_mac:
                    c["arp_from_board" if (spa == board or from_board_mac) else "arp_to_board"] += 1
                    continue
            unclassified["arp not naming the board"] += 1
            continue
        if et == 0x86DD:
            if len(p) < 40:
                unclassified["ipv6 short"] += 1
                continue
            nh = p[6]
            kind = "ipv6_other"
            if nh == 58 and len(p) > 40:
                t = p[40]
                kind = {133: "ipv6_rs", 134: "ipv6_ra", 135: "ipv6_ns", 136: "ipv6_na",
                        130: "ipv6_mld", 131: "ipv6_mld", 132: "ipv6_mld", 143: "ipv6_mld"}.get(t, f"ipv6_icmp_{t}")
            elif nh == 0:
                kind = "ipv6_hopbyhop (mld)"
            c[kind + ("_from_board" if from_board_mac else "")] += 1
            continue
        if et != 0x0800:
            unclassified[f"ethertype 0x{et:04x}"] += 1
            continue
        if len(p) < 20:
            unclassified["ipv4 short"] += 1
            continue
        ihl = (p[0] & 15) * 4
        proto = p[9]
        src, dst = ipaddress.ip_address(p[12:16]), ipaddress.ip_address(p[16:20])
        l4 = p[ihl:]
        from_board = src == board
        to_board = dst == board
        remote = dst if from_board else src
        bcast = dst.is_multicast or dst == ipaddress.ip_address("255.255.255.255") or str(dst).endswith(".255")
        if not (from_board or to_board):
            udp_ports = struct.unpack(">HH", l4[0:4]) if proto == 17 and len(l4) >= 4 else ()
            if from_board_mac and proto == 17 and set(udp_ports) & {67, 68}:
                # DHCP before the lease: from 0.0.0.0 to the broadcast address.
                c["dhcp"] += 1
            elif from_board_mac:
                unclassified[f"ipv4 from the board's MAC, other address, proto {proto}"] += 1
            else:
                unclassified[f"ipv4 not involving the board, proto {proto}"] += 1
            continue
        if proto == 6 and len(l4) >= 14:
            sport, dport, flags = struct.unpack(">HH", l4[0:4]) + (l4[13],)
            rport = dport if from_board else sport
            if rport in (53, 853) or (sport if from_board else dport) == 53:
                c["dns_tcp"] += 1
                continue
            is_relay = (str(remote), rport) in relay_ap
            syn = flags & 0x02 and not flags & 0x10
            if is_relay:
                c["tcp_relay_packets"] += 1
                relays_seen.add(str(remote))
                if syn and from_board:
                    tcp_syn_relay.add((str(remote), rport, sport))
            else:
                c["tcp_other_packets"] += 1
                other_tcp[f"port {rport}, {'relay address, other port' if str(remote) in relay_ip else 'not a relay'}"
                          + (", LAN" if remote.is_private else "")] += 1
                if syn and from_board:
                    tcp_syn_other.add((str(remote), rport, sport))
            continue
        if proto == 17 and len(l4) >= 8:
            sport, dport = struct.unpack(">HH", l4[0:4])
            ports = {sport, dport}
            if ports & {67, 68}:
                c["dhcp"] += 1
            elif ports & {53, 853}:
                c["dns_udp"] += 1
            elif 123 in ports:
                c["ntp"] += 1
            elif bcast and from_board:
                name = {5353: "mdns", 5355: "llmnr", 1900: "ssdp", 137: "netbios", 138: "netbios"}.get(dport, f"udp {dport}")
                c[f"mcast_bcast_{name}"] += 1
            else:
                c["udp_other"] += 1
                udp_other[f"port {dport if from_board else sport}{' (to board)' if to_board else ''}"] += 1
            continue
        if proto == 2:
            c["mcast_bcast_igmp"] += 1
            continue
        if proto == 1:
            t = l4[0] if l4 else -1
            c[f"icmp_type_{t}_{'from' if from_board else 'to'}_board"] += 1
            continue
        unclassified[f"ipv4 proto {proto}"] += 1

    out = {
        "window_s": round(span[1] - span[0], 1) if span[0] else 0,
        "counts": dict(sorted(c.items())),
        "tcp_relay_connections_opened_by_board": len(tcp_syn_relay),
        "tcp_relay_distinct_relays": len(relays_seen),
        "tcp_other_connections_opened_by_board": len(tcp_syn_other),
        "tcp_other_by_kind": dict(other_tcp),
        "udp_other_by_port": dict(udp_other),
        "unclassified": dict(unclassified),
        "relay_list": {"addr_ports": len(relay_ap)},
    }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
