"""Two single-use #066 reservations. All runtime material stays in the private root."""
import argparse
from contextlib import closing, ExitStack
import ipaddress
import json
from pathlib import Path
import queue
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from hotspot_capture import HotspotCapture
from hotspot_station import station_checker
import local_campaign as local
import provision
import observe
from peer import serve

REV = "6380fae761b967934c200e7cce439e0a043ed769"
ARCHIVE = "31627943008d03fa4b5efefa12c28712bc477755840b79448980ebef344ba31e"
EXPECTED = {
    "rx-c": ("45b6aa31a8e8be9a41ce696440a4429e0aa69c2553524f24907ac678fee0bbb0",
             "2668570c284505a48f62eac6db889007c34f0044650066d62d90d4eb50282ff6"),
    "rx-rust": ("e3202f685f53f701895ca79af643644906e8343e14b7a8ff75abdb9e65ae9d28",
                "5a02312afa2720b505dd4e131f1ff0891a8abd23645666029025a263416ef366"),
}
SOURCES = (*local.HOST_FILES, "rxdiag/campaign.py", "rxdiag/peer.py", "rxdiag/observe.py",
           "rxdiag/setup.ps1", "rxdiag/results.py")
def read(path):
    return json.loads(path.read_bytes())

def save(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(local.encoded(data))
    tmp.replace(path)

def sources():
    base = Path(subprocess.check_output(["git","-C",str(HERE),"rev-parse","--show-toplevel"],
                                        text=True).strip())
    head = subprocess.check_output(["git","-C",str(base),"rev-parse","HEAD"],text=True).strip()
    hashes = {}
    for name in SOURCES:
        path = (HERE/name).resolve()
        raw = path.read_bytes()
        blob = subprocess.check_output(["git","-C",str(base),"show",
                                        head+":"+path.relative_to(base).as_posix()])
        if raw.replace(b"\r\n", b"\n") != blob.replace(b"\r\n", b"\n"):
            raise ValueError("uncheckpointed runner source")
        hashes[name] = local.sha(raw)
    return head, hashes

def artifacts(root, case):
    from board import layout
    archive = HERE/"review-064/targets.zip"
    meta = read(HERE/"review-064/artifacts.json")
    if local.sha(archive.read_bytes()) != ARCHIVE:
        raise ValueError("reviewed archive mismatch")
    matched = root/"matched"/case
    matched.mkdir(parents=True, exist_ok=True)
    ids = meta["profiles"][case]["files"]
    if (ids["arti_runtime_probe.bin"], ids["arti_runtime_probe.elf"]) != EXPECTED[case]:
        raise ValueError("profile identity mismatch")
    with zipfile.ZipFile(archive) as z:
        for name, digest in ids.items():
            dest = matched/name
            data = z.read(case+"/"+name)
            if local.sha(data) != digest:
                raise ValueError("member identity mismatch")
            if not dest.exists():
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(data)
            if dest.read_bytes() != data:
                raise ValueError("matched directory differs from archive")
    layout(matched)
    return matched, ids

def database(root):
    return sqlite3.connect((root/"066.sqlite").as_uri()+"?mode=rw", uri=True)

def init(root):
    for name in ("058.sqlite","062.sqlite","066.sqlite"):
        if (root/name).exists():
            raise ValueError("campaign directory already allocated")
    with (root/"066.sqlite").open("xb"):
        pass
    with closing(database(root)) as db, db:
        db.execute("CREATE TABLE campaign(id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO campaign VALUES (?)", ("066-"+str(uuid.uuid4()),))
        db.execute("""CREATE TABLE cases(name TEXT PRIMARY KEY CHECK(name IN ('rx-c','rx-rust')),
                   manifest TEXT NOT NULL, reserved REAL NOT NULL)""")

def reserve(root, manifest):
    with closing(database(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        spent = [r[0] for r in db.execute("SELECT name FROM cases ORDER BY rowid")]
        if cid != manifest["campaign"] or spent+[manifest["case"]] != list(EXPECTED)[:len(spent)+1]:
            raise ValueError("wrong campaign, order or previously spent reservation")
        db.execute("INSERT INTO cases VALUES(?,?,?)",
                   (manifest["case"], local.sha(local.encoded(manifest)), time.time()))

class ReadyPeer:
    def __init__(self, host, port, validate):
        self.ready = queue.Queue(maxsize=1)
        self.events = []
        self.addresses = []
        self.result = {"status":"pending"}
        def record(name):
            self.events.append([name, time.time(), time.monotonic()])
        def station(addr):
            validate(addr)
            self.addresses.append(str(addr))
        def worker():
            acknowledged = False
            try:
                with socket.socket() as sock:
                    sock.bind((str(host), port))
                    sock.listen(1)
                    self.listener = sock
                    record("ready")
                    acknowledged = True
                    self.ready.put(True)
                    self.result = dict(status="completed", **serve(sock,station,320,record))
            except Exception as exc:
                self.result = dict(status="failed", error=type(exc).__name__)
                if not acknowledged:
                    self.ready.put(False)
            finally:
                record("terminal")
        self.thread = threading.Thread(target=worker, daemon=True)
        self.thread.start()
        if not self.ready.get(timeout=5):
            raise ValueError("peer bind/listen failed")

def run(root, case):
    h = root/"hotspot"
    cfg = read(h/"app.json")
    if cfg["capture_mode"]!="hotspot" or cfg["lease_policy"]!="observed-station" or cfg["board"] is not None:
        raise ValueError("unexpected endpoint policy")
    host,_ = local.endpoint(cfg)
    from capture_analysis import inspect_export
    sample = root/cfg["sample"]
    qual = inspect_export(sample,cfg)
    from capture_analysis import decoder
    interface = subprocess.check_output(decoder()+["-r",str(sample),"-c","1","-T","fields",
                                                  "-e","frame.interface_name"],timeout=8)
    if cfg["interface_guid"].strip("{}").lower().encode() not in interface.lower():
        raise ValueError("unmatched sample interface")
    if (qual["sha256"] != cfg["sample_sha256"] or not qual.get("frames")
            or qual["link_types"] != [1] or any(qual[k] for k in ("filtered","truncated","decode_errors","drops"))):
        raise ValueError("unqualified capture sample")
    matched, ids = artifacts(root,case)
    host_rev, hashes = sources()
    with closing(database(root)) as db:
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        spent = [r[0] for r in db.execute("SELECT name FROM cases ORDER BY rowid")]
    if spent+[case] != list(EXPECTED)[:len(spent)+1]:
        raise ValueError("unexpected case order")
    folder = h/case
    folder.mkdir()
    manifest = dict(campaign=cid, case=case, firmware_revision=REV, archive=ARCHIVE,
                    host_revision=host_rev, sources=hashes, artifacts=ids,
                    endpoint=str(host), port=cfg["port"], inventory_sha256=local.sha(local.encoded(cfg)))
    save(folder/"manifest.json",manifest)
    peer = ReadyPeer(host,cfg["port"],station_checker(cfg))
    cap = HotspotCapture(cfg["interface_guid"],folder)
    receipt = dict(case=case, manifest_sha256=local.sha(local.encoded(manifest)), terminal_basis=None)
    def frame(_):
        local.endpoint(cfg)
        if (not cap.alive() or not peer.thread.is_alive() or read(folder/"manifest.json") != manifest
                or read(h/"app.json") != cfg):
            raise ValueError("capture, peer or manifest changed")
        record = host.packed + struct.pack(">H", cfg["port"]) + bytes(52)
        return provision.uart_frame(h/"temporary.json",record,0)

    phase = 0
    def receive(raw):
        nonlocal phase
        line = observe.receive(raw)
        if line and line.startswith('{"boot_elf"'):
            phase = 1
        if line and line.startswith("SG27 "):
            event = json.loads(line[5:])
            if phase == 1 and event == {"event":"ram_storage_rc","value":0}:
                phase = 2
            elif phase == 2 and event == {"event":"ram_storage_ack","value":1}:
                phase = 3
        if line == "SG52 INPUT" and phase != 3:
            raise ValueError("unordered RAM provisioning")
        if raw == b'SG27 {"event":"result","status":"FAIL","reason":"deadline"}':
            line = '{"event": "result", "status": "FAIL", "reason": "deadline", "rc": null}'
        if line and line.startswith('{"event": "result"') and phase == 3:
            receipt["terminal_basis"] = "device-result"
        return line

    with ExitStack() as board:
        try:
            with cap:
                board.enter_context(local.installation(root,folder,cfg,matched))
                if not cap.alive() or not peer.thread.is_alive():
                    raise ValueError("readiness lost before diagnostic boot")
                receipt["boot"] = cap.stamp("boot")
                until = time.monotonic()+252
                try:
                    args = SimpleNamespace(elf=matched/"arti_runtime_probe.elf", case=case,
                                           output=folder/"device.uart")
                    provision.run(args,frame_builder=frame,before_write=lambda _:reserve(root,manifest),
                                  deadline_seconds=252,receive_filter=receive)
                finally:
                    if receipt["terminal_basis"] is None:
                        time.sleep(max(0, until-time.monotonic()))
                    receipt["terminal"] = cap.stamp("terminal")
                    time.sleep(5)
                    receipt["stopped"] = cap.stamp("tail")
        finally:
            # One peer lifetime, including accept and the final close deadline.
            peer.listener.close()
            peer.thread.join(18)
            if peer.thread.is_alive():
                peer.result = {"status":"unconfirmed"}
            save(folder/"peer.json",dict(events=peer.events, result=peer.result, addresses=peer.addresses))
            receipt.update(peer=[e[0] for e in peer.events], capture_ready=getattr(cap,"ready_at",None),
                           continuous=cap.continuous, drops=cap.drops, recorder_clocks=getattr(cap,"clocks",{}),
                           process_wall=getattr(cap,"process_wall",None))
            for name,key in (("tether.jsonl","tether_sha256"),("device.uart","uart_sha256"),
                             ("hotspot.pcapng","capture_sha256"),("peer.json","peer_sha256")):
                if (folder/name).is_file():
                    receipt[key] = local.sha((folder/name).read_bytes())
            save(folder/"receipt.json",receipt)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("action",choices=["init",*EXPECTED])
    args = p.parse_args()
    root = local.private_root(args.root)
    if args.action == "init":
        init(root)
    else:
        import msvcrt
        with (root/"runner.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            run(root,args.action)
