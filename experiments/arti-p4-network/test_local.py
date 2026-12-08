"""Synthetic Ethernet exports and loopback controls. No UART, SSH or LAN sockets."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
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
from local_campaign import ALLOCATION, init, ledger, reserve, endpoint, sha, encoded
from provision import uart_frame
import zlib

MAC = bytes.fromhex("020000000001")
AP = bytes.fromhex("020000000002")
BOARD, HOST, DHCP = ("192.0.2." + str(i) for i in (4,8,1))
CFG = dict(board=BOARD,host=HOST,approved_lan="192.0.2.0/24",station_mac=MAC.hex(":"),
           bssid=AP.hex(":"),dhcp_server=DHCP,boundary="serving-ap-decrypted-station",
           association_verified=True,unfiltered=True,direction_verified=True)
RECEIPT = dict(continuous=True,terminal_basis="device-result",process_wall=[99.1,114.9],capture_ready=101,boot=102,terminal=108,stopped=114,
               recorder_clocks={k:[t,t-90] for k,t in zip(("recorder_start","ready","boot","terminal","tail","recorder_stopped"), (99,101,102,108,114,115))},drops=0,peer=["accept"])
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

    def test_interval_and_independent_findings(self):
        from capture_analysis import dimensions
        import copy
        path = self.root/"timing.pcap"
        path.write_bytes(pcap(self.frames))
        stats = inspect_export(path,CFG,PORT)
        self.assertEqual((stats["first_packet"],stats["last_packet"]), (100,104))
        self.assertEqual(verdict(stats,CFG,RECEIPT,1),"PASS")  # pre-ready packet and quiet tail
        for changes in (dict(first_packet=0),dict(last_packet=116),dict(last_packet=float("inf")),
                        dict(first_packet=float("nan")),dict(first_packet=105)):
            self.assertEqual(verdict(dict(stats,**changes),CFG,RECEIPT,1),"INCONCLUSIVE")
        for key,pair in (("ready",[116,11]),("terminal",[108,float("nan")]),
                         ("recorder_stopped",[115,14]),("tail",[114,16])):
            rec=copy.deepcopy(RECEIPT)
            rec["recorder_clocks"][key]=pair
            self.assertEqual(verdict(stats,CFG,rec,1),"INCONCLUSIVE")
        rec=dict(RECEIPT,peer=[])
        result=dimensions(stats,CFG,rec,1)
        self.assertEqual((result["coverage"],result["peer_corroboration"]),("PASS","MISMATCH"))
        for lifetime in ([114,100],[float("inf"),115],[101,113],None):
            self.assertEqual(verdict(stats,CFG,dict(rec,process_wall=lifetime),1),"INCONCLUSIVE")
        del rec["recorder_clocks"]
        self.assertEqual(verdict(stats,CFG,rec,1),"INCONCLUSIVE")
        path.write_bytes(pcap(self.frames+[udp(BOARD,HOST,40001,53,bytes(48))]))
        prohibited = inspect_export(path,CFG,PORT)
        self.assertEqual(verdict(prohibited,CFG,rec,1),"FAIL")
        self.assertEqual(verdict(stats,CFG,dict(RECEIPT,terminal_basis=None),1),"INCONCLUSIVE")

    def test_completed_recorder_process_time(self):
        import subprocess
        import sys
        if sys.platform != "win32":
            self.skipTest("Windows process FILETIME")
        from hotspot_capture import process_interval
        start = time.time()
        with subprocess.Popen([sys.executable,"-c","pass"]) as proc:
            proc.wait(timeout=5)
            created,stopped = process_interval(proc)
        self.assertLessEqual(start-.001,created)
        self.assertLessEqual(created,stopped)
        self.assertLessEqual(stopped,time.time()+.001)

    def test_departure_requires_current_matching_station(self):
        from hotspot_evidence import observed_departure
        mac=MAC.hex(":")
        stamp=time.time()
        path=self.root/"tether.jsonl"
        self.assertFalse(observed_departure(self.root,mac,stamp))
        for rows in ([[]], [[AP.hex(":")],[]], [[mac],[mac]], [[mac],[AP.hex(":")]]):
            path.write_text("".join(json.dumps(dict(ms=(stamp+i*.01)*1000,clients=row))+"\n"
                                    for i,row in enumerate(rows)))
            self.assertFalse(observed_departure(self.root,mac,stamp))
        path.write_text(json.dumps(dict(ms=(stamp-2)*1000,clients=[mac]))+"\n"+
                        json.dumps(dict(ms=stamp*1000,clients=[]))+"\n")
        self.assertFalse(observed_departure(self.root,mac,stamp))

    def test_identity_binding(self):
        init(self.root)
        case = self.root/"cold"
        case.mkdir()
        with ledger(self.root) as db:
            cid = db.execute("SELECT id FROM campaign").fetchone()[0]
        manifest = dict(ALLOCATION, case="cold", permitted_cases={"cold":0},campaign=cid, artifacts={"image":"demo"},
                        inventory_sha256=sha(encoded(CFG)))
        reserve(self.root,manifest)
        (case/"manifest.json").write_bytes(encoded(manifest))
        (case/"receipt.json").write_bytes(encoded(dict(case="cold",manifest_sha256=sha(encoded(manifest)))))
        with patch("local_campaign.endpoint"), patch("local_campaign.artifacts",return_value={"image":"other"}):
            with self.assertRaisesRegex(ValueError,"binding"):
                analyze(self.root,"cold",CFG,self.root)
        manifest["campaign"] = "other"
        (case/"manifest.json").write_bytes(encoded(manifest))
        with patch("local_campaign.endpoint"), self.assertRaisesRegex(ValueError,"binding"):
            analyze(self.root,"cold",CFG,self.root)

    def test_ledger(self):
        init(self.root)
        campaign = json.loads((self.root / "campaign.json").read_bytes())
        def manifest(case, cost):
            return dict(campaign, case=case, permitted_cases={case: cost})
        with self.assertRaises(FileExistsError):
            init(self.root)
        for case, cost in (("positive",1), ("pending-loss",2), ("held",1)):
            with self.assertRaisesRegex(ValueError, "unallocated"):
                reserve(self.root,manifest(case,cost))
        with self.assertRaisesRegex(ValueError,"cold qualification"):
            reserve(self.root,manifest("held",2))
        reserve(self.root,manifest("cold",0))
        with ledger(self.root) as db:
            db.execute("UPDATE cases SET started=0")
            db.execute("UPDATE campaign SET qualified_cold='synthetic-receipt'")
        def attempt(_):
            try:
                reserve(self.root,manifest("held",2))
                return True
            except (ValueError,sqlite3.IntegrityError):
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(attempt,range(2))),1)
        with self.assertRaisesRegex(ValueError,"backoff"):
            reserve(self.root,manifest("linger",2))
        with ledger(self.root) as db:
            db.execute("UPDATE cases SET started=0")
            self.assertEqual(db.execute("SELECT SUM(legs) FROM cases").fetchone(),(2,))
        with self.assertRaises(sqlite3.IntegrityError):
            reserve(self.root,manifest("held",2))
        with ledger(self.root) as db:
            db.execute("INSERT INTO cases VALUES ('overflow-control','',5,0)")
        with self.assertRaisesRegex(ValueError,"budget"):
            reserve(self.root,manifest("linger",2))
        with self.assertRaisesRegex(ValueError,"allocation manifest"):
            reserve(self.root,dict(manifest("identity",1),maximum=10))

    def test_closed_ledger(self):
        path = self.root / "058.sqlite"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE campaign (id TEXT)")
            db.execute("INSERT INTO campaign VALUES ('historical')")
        before = path.read_bytes()
        with ledger(self.root,read_only=True) as db:
            self.assertEqual(db.execute("SELECT id FROM campaign").fetchone(),("historical",))
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM campaign")
        with self.assertRaises(ValueError):
            init(self.root)
        with self.assertRaises(ValueError), ledger(self.root):
            pass
        self.assertEqual(path.read_bytes(),before)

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
        self.stress_measurements(candidate=False)

    def test_candidate_exchange_bounds(self):
        self.stress_measurements(candidate=True)

    def stress_measurements(self,candidate):
        import replay
        import zipfile
        here = Path(__file__).resolve().parent
        template = (here/"evidence/review-cold.uart").read_bytes().splitlines()
        def event(name, value):
            return b"SG27 " + json.dumps(dict(event=name,value=value)).encode()
        for profile in ("held","linger"):
            with zipfile.ZipFile(here/("review-060/targets.zip" if candidate else "local-targets.zip")) as archive:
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
            if candidate:
                if profile == "linger":
                    retire[:0] = [("stress_wait_enter",90),("stress_wait_exit",850101)]
                retire[:0] = [("stress_setup_start",5),("stress_setup_end",50),("stress_setup_rc",0),
                              ("stress_ready_rc",0),("stress_ready_at",70)]
            rows[pos:pos+1] = [event(*x) for x in retire]
            pos += len(retire)+1  # The worker emits phase 5 before the outer measurements.
            values = [("due",100),("call",101),("return",200),("release",850103),("ack",850109),
                      ("charged",1),("short",34),("denied",1),("beats",5),("io",300)]
            if candidate:
                values[:0] = [("io_start",220),("submitted",235),("flushed",250),("io_end",300),
                              ("io_rc",0),("io_charged",1),("retire_start",850105)]
            rows[pos:pos] = [event("stress_"+key,val) for key,val in values]
            raw = b"\n".join(rows)
            replay.validate(self.root,raw,profile)
            invalid = [("return",500101),("charged",0),("short",0),("beats",0),("io",900000)]
            if candidate:
                invalid += [("io_end",450221),("io_charged",0),("release",270),("io_rc",1),
                            ("ready_at",102),("flushed",301)]
            for key, bad in invalid:
                original_value = dict(retire).get("stress_"+key,dict(values).get(key))
                self.assertIsNotNone(original_value)
                wrong = raw.replace(event("stress_"+key,original_value),event("stress_"+key,bad))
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
        checked = Event()
        def record(clients):
            with witness.open("a") as out:
                out.write(json.dumps(dict(ms=time.time()*1000,clients=clients))+"\n")
        def lost(accepted_at):
            departure = loss.is_set() and observed_departure(self.root, mac, accepted_at)
            if loss.is_set() and not departure:
                checked.set()
            return departure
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
                self.assertTrue(checked.wait(2))
                self.assertEqual(peer.events,["accept","offered","netinfo"])
                record([])
                handshake(connect())
            peer.worker.join(5)
        finally:
            peer.finish()
        self.assertIn("closed-after-station-loss",peer.events)

    def test_eof_before_versions_then_reaccept(self):
        self.early_close()

    def test_two_role_echo_peer(self):
        tls_material(self.root)
        peer=Peer(self.root,"held",duration=5)
        addr=("127.0.0.1",int.from_bytes(peer.record[4:6],"big"))
        try:
            with socket.create_connection(addr,timeout=2) as progress:
                progress.sendall(b"P")
                self.assertEqual(progress.recv(1),b"P")
                with socket.create_connection(addr,timeout=2):
                    progress.sendall(b"M")
                    self.assertEqual(progress.recv(1),b"M")
        finally:
            peer.finish()
        self.assertEqual([x["phase"] for x in peer.timings],
            ["accept","validated","setup-received","setup-sent","accept","validated","measured-received","measured-sent"])
        stamps=[x["elapsed_us"] for x in peer.timings]
        self.assertEqual(stamps,sorted(stamps))

    def test_injected_broken_pipe_reaccept(self):
        import threading
        injected = threading.Event()
        original = Peer.leg
        def fail_first(peer, conn, addr, index, accepted_at):
            if index == 0:
                injected.set()
                raise BrokenPipeError()
            return original(peer,conn,addr,index,accepted_at)
        with patch.object(Peer,"leg",fail_first):
            self.early_close(injected)

    def test_broken_pipe_before_identity_offer_is_failure(self):
        import ssl
        tls_material(self.root)
        with patch.object(Peer, "leg", side_effect=BrokenPipeError):
            peer = Peer(self.root, "identity", duration=3)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            with ctx.wrap_socket(socket.create_connection(("127.0.0.1",
                    int.from_bytes(peer.record[4:6],"big")),timeout=2),server_hostname="fixture.invalid"):
                peer.worker.join(3)
            with self.assertRaises(ValueError):
                peer.finish()
            self.assertEqual(peer.errors,["BrokenPipeError"])

    def early_close(self,injected=None):
        import ssl
        tls_material(self.root)
        peer = Peer(self.root,"pending-loss",duration=8)
        addr = ("127.0.0.1", int.from_bytes(peer.record[4:6],"big"))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname=False
        ctx.verify_mode=ssl.CERT_NONE  # TLS transport control only. Rust tests perform identity verification.
        try:
            with ctx.wrap_socket(socket.create_connection(addr,timeout=2),server_hostname="fixture.invalid"):
                if injected is not None:
                    self.assertTrue(injected.wait(2))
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
