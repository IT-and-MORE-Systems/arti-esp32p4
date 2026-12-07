"""Synthetic Ethernet exports and loopback controls. No UART, SSH or LAN sockets."""
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
from pathlib import Path
import socket
import sqlite3
import struct
import tempfile
import time
import unittest
from unittest.mock import patch

from capture_analysis import inspect_export, verdict, metadata, analyze
from channel_fixture import Peer, tls_material
from local_campaign import init, ledger, reserve, endpoint, sha, encoded
from provision import uart_frame
import zlib

MAC = bytes.fromhex("020000000001")
AP = bytes.fromhex("020000000002")
BOARD, HOST, DHCP = ("192.0.2." + str(i) for i in (4,8,1))
CFG = dict(board=BOARD,host=HOST,approved_lan="192.0.2.0/24",station_mac=MAC.hex(":"),
           bssid=AP.hex(":"),dhcp_server=DHCP,boundary="serving-ap-decrypted-station",
           association_verified=True,unfiltered=True,direction_verified=True)
RECEIPT = dict(continuous=True,capture_ready=1,boot=2,terminal=8,stopped=14,drops=0,peer=["accept"])
PORT = 24058


def packet(src,dst,proto,payload, incoming=False):
    a,b = (MAC,AP) if incoming else (AP,MAC)
    header = struct.pack(">BBHHHBBH4s4s",69,0,20+len(payload),0,0,64,proto,0,
                         socket.inet_aton(src),socket.inet_aton(dst))
    return a+b+b"\x08\x00"+header+payload


def tcp(src,dst,sp,dp,seq,flags,incoming=False):
    data = struct.pack(">HHIIBBHHH",sp,dp,seq,0,80,flags,4096,0,0)
    return packet(src,dst,6,data,incoming)

def udp(src,dst,sp,dp,body,incoming=False):
    return packet(src,dst,17,struct.pack(">HHHH",sp,dp,8+len(body),0)+body,incoming)

def dhcp(reply):
    body = bytearray(240)
    body[:4] = bytes([2 if reply else 1,1,6,0])
    body[4:8] = b"demo"
    body[28:34] = MAC
    body[236:] = bytes.fromhex("63825363")
    body.extend(bytes([53,1,5 if reply else 3,255]))
    return udp(DHCP if reply else "0.0.0.0","255.255.255.255",67 if reply else 68,68 if reply else 67,body,reply)

def pcap(frames,truncated=False):
    data = struct.pack("<IHHIIII",0xa1b2c3d4,2,4,0,0,262144,1)
    for i,frame in enumerate(frames):
        data += struct.pack("<IIII",100+i,0,len(frame),len(frame)+int(truncated and i==0)) + frame
    return data

def ng_block(kind,body):
    return struct.pack("<II",kind,12+len(body))+body+struct.pack("<I",12+len(body))

def filtered_pcapng(frames):
    data = ng_block(0x0a0d0d0a,struct.pack("<IHHq",0x1a2b3c4d,1,0,-1))
    # IDB if_filter option: filter type zero and the ASCII pcap expression.
    option=b"\0tcp"
    data += ng_block(1,struct.pack("<HHIHH",1,0,262144,11,len(option))+option+bytes(4))
    for i,frame in enumerate(frames):
        data += ng_block(6,struct.pack("<IIIII",0,0,i*1000000,len(frame),len(frame))+frame+bytes((-len(frame))%4))
    return data

class LocalControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.syn = tcp(BOARD,HOST,41000,PORT,10,2)
        self.frames = [dhcp(False),dhcp(True),self.syn,self.syn,tcp(HOST,BOARD,PORT,41000,20,18,True)]

    def check_export(self, raw, expected, cfg=CFG):
        path = self.root/"synthetic.pcap"
        path.write_bytes(raw)
        stats = inspect_export(path,cfg,PORT)
        self.assertEqual(verdict(stats,cfg,RECEIPT,1), expected, stats)
        return stats

    def test_synthetic_traffic_and_retransmission(self):
        stats = self.check_export(pcap(self.frames),"PASS")
        self.assertEqual(stats["sessions"],1)
        for port in (53,5353,5355,123,2468):
            with self.subTest(port=port):
                self.check_export(pcap(self.frames+[udp(BOARD,HOST,40000,port,bytes(48))]),"FAIL")
        for extra in (tcp(BOARD,DHCP,41000,PORT,50,2),tcp(BOARD,HOST,41000,PORT+1,50,2),
                      tcp(BOARD,HOST,41000,PORT,51,2), AP+MAC+b"\x86\xdd"+bytes.fromhex("60000000")+struct.pack(">HBB",0,59,64)+bytes(32)):
            self.check_export(pcap(self.frames+[extra]),"FAIL")

    def test_synthetic_missing_coverage(self):
        self.check_export(pcap(self.frames,True),"INCONCLUSIVE")
        self.check_export(filtered_pcapng(self.frames),"INCONCLUSIVE")
        self.check_export(pcap(self.frames[:-1]),"INCONCLUSIVE")
        self.check_export(pcap(self.frames[1:]),"INCONCLUSIVE")
        self.check_export(pcap(self.frames),"INCONCLUSIVE",dict(CFG,boundary="gateway"))
        self.check_export(pcap(self.frames),"INCONCLUSIVE",dict(CFG,station_mac="02:00:00:00:00:ee"))
        with self.assertRaises((ValueError,struct.error)):
            metadata(filtered_pcapng(self.frames)[:-1])

    def test_synthetic_hotspot_pre_translation(self):
        # The board can query the hotspot resolver without causing a matching
        # upstream query. The PC may also send independent DNS on its own.
        cfg = dict(CFG, boundary="windows-hotspot-pre-ics",capture_mode="hotspot")
        dns = udp(BOARD,HOST,40001,53,bytes(48))
        self.assertEqual(self.check_export(pcap(self.frames+[dns]), "FAIL", cfg)["unexpected_dns"], 1)
        pc_dns = bytes.fromhex("020000000003020000000004") + dns[12:]
        pc_dns = pc_dns[:26] + socket.inet_aton(HOST) + pc_dns[30:]
        self.check_export(pcap(self.frames+[pc_dns]), "PASS", cfg)
        self.check_export(pcap(self.frames), "INCONCLUSIVE", dict(cfg,association_verified=False))
        self.check_export(pcap(self.frames), "INCONCLUSIVE", dict(cfg,boundary="ethernet"))

    def test_vlan_duplicate_and_lease_change(self):
        # The hotspot driver can present tagged and untagged copies.
        tagged = self.syn[:12] + bytes.fromhex("81000000") + self.syn[12:]
        more = self.frames + [tagged]
        self.assertEqual(self.check_export(pcap(more), "PASS")["sessions"], 1)
        second = "192.0.2.21"
        more.extend([tcp(second,HOST,41000,PORT,10,2),
                     tcp(HOST,second,PORT,41000,20,18,True)])
        cfg = dict(CFG, observed_addresses=[BOARD,second])
        path = self.root / "leases.pcap"
        path.write_bytes(pcap(more))
        stats = inspect_export(path,cfg,PORT)
        self.assertEqual(stats["sessions"], 2)
        self.assertTrue(stats["flows_complete"])

    def test_dhcp_release_to_verified_server(self):
        def release(server):
            body = bytearray(240)
            body[:4] = bytes([1,1,6,0])
            body[12:16] = socket.inet_aton(BOARD)
            body[28:34] = MAC
            body[236:] = bytes.fromhex("63825363")
            body.extend(bytes([53,1,7,54,4])+socket.inet_aton(server)+bytes([255]))
            return udp(BOARD,DHCP,68,67,body)
        self.check_export(pcap(self.frames+[release(DHCP)]),"PASS")
        self.check_export(pcap(self.frames+[release(HOST)]),"FAIL")

    def test_station_checker_rejects_wrong_interface_or_mac(self):
        import ctypes
        from ctypes import wintypes
        import sys
        if sys.platform != "win32":
            self.skipTest("Windows IP Helper ABI")
        from hotspot_station import Neighbor, station_checker
        addr = ipaddress.IPv4Address(BOARD)
        row = Neighbor(index=7,length=6,ipv4=int.from_bytes(addr.packed,sys.byteorder),kind=3)
        row.physical[:6] = MAC
        table = bytes(wintypes.DWORD(1)) + bytes(row)
        class Tables:
            index = 7
            def GetBestInterface(self, address, output):
                output._obj.value = self.index
                return 0
            def GetIpNetTable(self, output, size, order):
                size._obj.value = len(table)
                if output is None:
                    return 122
                ctypes.memmove(output, table, len(table))
                return 0
        api = Tables()
        with patch("ctypes.WinDLL",return_value=api):
            cfg = dict(CFG, interface_index=7)
            check = station_checker(cfg)
            check(addr)
            with self.assertRaises(ValueError):
                station_checker(dict(cfg,station_mac=AP.hex(":")))(addr)
            with self.assertRaises(ValueError):
                check(ipaddress.IPv4Address("203.0.113.1"))
            api.index = 8
            with self.assertRaises(ValueError):
                check(addr)

    def test_identity_binding(self):
        init(self.root)
        case = self.root/"positive"
        case.mkdir()
        with ledger(self.root) as db:
            cid = db.execute("SELECT id FROM campaign").fetchone()[0]
        manifest = dict(case="positive", permitted_cases={"positive":1},campaign=cid, artifacts={"image":"demo"},
                        inventory_sha256=sha(encoded(CFG)))
        reserve(self.root,manifest)
        (case/"manifest.json").write_bytes(encoded(manifest))
        (case/"receipt.json").write_bytes(encoded(dict(case="positive",manifest_sha256=sha(encoded(manifest)))))
        with patch("local_campaign.endpoint"), patch("local_campaign.artifacts",return_value={"image":"other"}):
            with self.assertRaisesRegex(ValueError,"binding"):
                analyze(self.root,"positive",CFG,self.root)
        manifest["campaign"] = "other"
        (case/"manifest.json").write_bytes(encoded(manifest))
        with patch("local_campaign.endpoint"), self.assertRaisesRegex(ValueError,"binding"):
            analyze(self.root,"positive",CFG,self.root)

    def test_ledger(self):
        init(self.root)
        with ledger(self.root) as db:
            cid = db.execute("SELECT id FROM campaign").fetchone()[0]
        def attempt():
            try:
                reserve(self.root,dict(campaign=cid,case="pending-loss",permitted_cases={"pending-loss":2}))
                return True
            except (ValueError,sqlite3.IntegrityError):
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(lambda _:attempt(), range(2))),1)
        with ledger(self.root) as db:
            self.assertEqual(db.execute("SELECT SUM(legs) FROM cases").fetchone(),(2,))
        with self.assertRaises(ValueError):
            reserve(self.root,dict(campaign=cid,case="channel-loss",permitted_cases={"channel-loss":1}))

    def test_lan_and_uart(self):
        cfg = dict(host="10.58.0.1",board="10.58.0.2",approved_lan="10.58.0.0/24",interface_index=3)
        endpoint(cfg,inspect=False)
        for host in ("0.0.0.0","fixture.invalid","203.0.113.1",cfg["board"],"10.58.0.0"):
            with self.assertRaises(ValueError):
                endpoint(dict(cfg,host=host),inspect=False)
        credentials = self.root/"synthetic.json"
        credentials.write_text('{"ssid":"synthetic","password":"synthetic"}')
        frame = uart_frame(credentials,bytes(58),5)
        self.assertEqual((len(frame),frame[168],frame[-4:]),(173,5,struct.pack("<I",zlib.crc32(frame[:-4]))))

    def test_synthetic_stress_measurements(self):
        import replay
        import zipfile
        here = Path(__file__).resolve().parent
        template = (here/"evidence/review-cold.uart").read_bytes().splitlines()
        def event(name, value):
            return b"SG27 " + json.dumps(dict(event=name,value=value)).encode()
        for profile in ("held","linger"):
            with zipfile.ZipFile(here/"local-targets.zip") as archive:
                for name in ("arti_runtime_probe.elf","arti_runtime_probe.bin"):
                    (self.root/name).write_bytes(archive.read(profile+"/"+name))
            rows = template.copy()
            boot = json.loads(rows[0])
            boot["boot_elf"] = sha((self.root/"arti_runtime_probe.elf").read_bytes())
            rows[0] = json.dumps(boot).encode()
            pos = next(i for i,row in enumerate(rows) if b'"cold_denied"' in row)
            retire = [("rx_peak_bytes",1),("tx_peak_bytes",1),("heartbeat_max_us",5),
                      ("retire_us",850002),("owned_workers",0)]
            if profile == "linger":
                retire[:0] = [("stress_native_bytes",65536),("stress_native_deferred",1),("stress_close_rc",0)]
            rows[pos:pos+1] = [event(*x) for x in retire]
            pos += len(retire)+1  # The worker emits phase 5 before the outer measurements.
            values = [("due",100),("call",101),("return",200),("release",850103),("ack",850109),
                      ("charged",1),("short",34),("denied",1),("beats",5),("io",300)]
            rows[pos:pos] = [event("stress_"+key,val) for key,val in values]
            raw = b"\n".join(rows)
            replay.validate(self.root,raw,profile)
            for key, bad in (("return",500101),("charged",0),("short",0),("beats",0),("io",900000)):
                wrong = raw.replace(event("stress_"+key,dict(values)[key]),event("stress_"+key,bad))
                with self.assertRaises(ValueError):
                    replay.validate(self.root,wrong,profile)

    def test_replacement_after_confirmed_departure_without_tcp_eof(self):
        import ssl
        from threading import Event
        from contextlib import ExitStack
        from hotspot_evidence import observed_departure
        tls_material(self.root)
        mac = MAC.hex(":")
        witness = self.root / "tether.jsonl"
        loss = Event()
        def record(clients):
            with witness.open("a") as out:
                out.write(json.dumps(dict(ms=time.time()*1000,clients=clients))+"\n")
        def lost(accepted_at):
            return loss.is_set() and observed_departure(self.root, mac, accepted_at)
        peer = Peer(self.root, "channel-loss",duration=12,station_lost=lost)
        addr = ("127.0.0.1",int.from_bytes(peer.record[4:6],"big"))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        def handshake(conn):
            conn.sendall(struct.pack(">HBHH",0,7,2,5))
            cells = bytearray()
            while not cells.endswith(bytes(498)):
                block = conn.recv(4096)
                self.assertTrue(block)
                cells.extend(block)
            netinfo = struct.pack(">IBB",0,4,4)+socket.inet_aton(addr[0])+bytes(1)
            conn.sendall(struct.pack(">IB",0,8)+netinfo.ljust(509,bytes(1)))
        try:
            with ExitStack() as stack:
                record([mac])
                def connect():
                    return stack.enter_context(ctx.wrap_socket(socket.create_connection(addr,timeout=4),
                                               server_hostname="fixture.invalid"))
                handshake(connect())
                loss.set()
                record([mac])
                self.assertFalse(lost(time.time()-.1))
                record([])
                handshake(connect())
            peer.worker.join(5)
        finally:
            peer.finish()
        self.assertIn("closed-after-station-loss",peer.events)

    def test_eof_before_versions_then_reaccept(self):
        import ssl
        tls_material(self.root)
        peer = Peer(self.root,"pending-loss",duration=8)
        addr = ("127.0.0.1", int.from_bytes(peer.record[4:6],"big"))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname=False
        ctx.verify_mode=ssl.CERT_NONE  # TLS transport control only. Rust tests perform identity verification.
        try:
            with ctx.wrap_socket(socket.create_connection(addr,timeout=2),server_hostname="fixture.invalid"):
                pass
            with ctx.wrap_socket(socket.create_connection(addr,timeout=2),server_hostname="fixture.invalid") as conn:
                conn.sendall(struct.pack(">HBHH",0,7,2,5))
                data = bytearray()
                while not data.endswith(bytes(498)):
                    block = conn.recv(4096)
                    self.assertTrue(block)
                    data.extend(block)
                netinfo = struct.pack(">IBB",0,4,4)+socket.inet_aton(addr[0])+b"\0"
                conn.sendall(struct.pack(">IB",0,8)+netinfo.ljust(509,b"\0"))
        finally:
            peer.worker.join(9)
            peer.finish()

if __name__ == "__main__":
    unittest.main()
