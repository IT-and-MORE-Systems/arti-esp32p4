"""One #074 infrastructure-WLAN echo case with the review-070 ps-min image.

The board joins the existing infrastructure WLAN with the stored private
credentials. The controlled one-shot peer listens on the numeric address of the
Windows Ethernet interface. Windows Mobile Hotspot stays off.

The capture is PEER-SIDE ONLY: dumpcap on that Ethernet interface, filtered to
frames to or from the board's station MAC. It shows what reached or left the
peer's interface. It has no association witness and no whole-device coverage.
The serving AP, band and BSSID stay unverified.
"""
import argparse
from contextlib import closing, ExitStack
import ipaddress
import json
from pathlib import Path
import re
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import time
import uuid
from types import SimpleNamespace

import ps_campaign as pc
from ps_campaign import local, observe, provision, read, save, ReadyPeer
from ps_telemetry import interpret

CASE = "infra-ps-min"
PROFILE = "ps-min"
LEDGER = "074.sqlite"
CLOSED = ("058.sqlite", "062.sqlite", "066.sqlite", "072.sqlite")
SOURCES = (*pc.SOURCES, "rxdiag/infra_campaign.py")
MAC = re.compile(r"(?:[a-f0-9]{2}:){5}[a-f0-9]{2}")
# Byte-specific receive points in pipeline order (observe.decode names).
BYTE_POINTS = ("SDIO byte", "negotiated Hosted checksum mode", "netif byte", "netif up", "pbuf",
               "TCP header", "TCP checksum", "TCP length", "active PCB", "in-window", "accepted byte",
               "native byte", "consumer byte", "successful probe")

ADAPTER = r"""
$ErrorActionPreference = 'Stop'
$direct = @(Get-NetAdapter -IncludeHidden | Where-Object {
    $_.Status -eq 'Up' -and $_.InterfaceDescription -like 'Microsoft Wi-Fi Direct Virtual Adapter*' })
if ($direct.Count -ne 0) { exit 4 }
$routes = @(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0')
$a = @(Get-NetAdapter -Physical | Where-Object {
    $_.Status -eq 'Up' -and $_.PhysicalMediaType -eq '802.3' -and ($routes.InterfaceIndex -contains $_.ifIndex) })
if ($a.Count -ne 1) { exit 2 }
$ip = @(Get-NetIPAddress -InterfaceIndex $a[0].ifIndex -AddressFamily IPv4 | Where-Object AddressState -eq 'Preferred')
if ($ip.Count -ne 1) { exit 3 }
@{index=[int]$a[0].ifIndex; guid=$a[0].InterfaceGuid.ToString(); host=$ip[0].IPAddress;
  prefix=[int]$ip[0].PrefixLength} | ConvertTo-Json -Compress
"""


def adapter():
    """The single Up physical Ethernet adapter holding a default route. Hotspot off."""
    result = subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",
                             ". ([scriptblock]::Create([Console]::In.ReadToEnd())); exit $LASTEXITCODE"],
                            input=ADAPTER.encode("ascii"), capture_output=True, timeout=20)
    if result.returncode == 4:
        raise ValueError("Wi-Fi Direct hotspot adapter is up")
    if result.returncode:
        raise ValueError("no unique Ethernet adapter with a preferred IPv4 address and default route")
    facts = json.loads(result.stdout)
    host = ipaddress.IPv4Address(facts["host"])
    lan = ipaddress.IPv4Interface(f"{host}/{facts['prefix']}").network
    if not any(lan.subnet_of(p) for p in local.PRIVATE):
        raise ValueError("Ethernet subnet is not private")
    return dict(interface_index=facts["index"], interface_guid=facts["guid"], host=str(host),
                approved_lan=str(lan))


def prepare(root, previous, credentials):
    """Write the private #074 inventory from the live adapter and the #072 inventory."""
    old = read(previous/"hotspot/app.json")
    if not MAC.fullmatch(old["station_mac"]):
        raise ValueError("invalid station MAC")
    cfg = dict(adapter(), capture_mode="ethernet-peer", lease_policy="observed-station", board=None,
               station_mac=old["station_mac"], port=old["port"], credentials=str(credentials.resolve()),
               credentials_sha256=local.sha(credentials.read_bytes()),
               **{k: old[k] for k in ("identity_log", "guard_reference", "recovery")})
    with socket.socket() as probe:  # Numeric bind check only; nothing accepts here.
        probe.bind((cfg["host"], cfg["port"]))
        probe.listen(1)
    (root/"ethernet").mkdir(exist_ok=True)
    save(root/"ethernet/app.json", cfg)
    return cfg


def endpoint(cfg):
    now = adapter()
    if any(cfg[k] != v for k, v in now.items()):
        raise ValueError("Ethernet interface, address or subnet changed")
    return ipaddress.IPv4Address(cfg["host"])


def capture_filter(mac):
    if not MAC.fullmatch(mac or ""):
        raise ValueError("invalid station MAC")
    return "ether host " + mac


class EthernetCapture:
    """Peer-side recorder on the Ethernet interface, limited to the board's frames."""
    def __init__(self, guid, folder, station_mac):
        self.guid = uuid.UUID(guid.strip("{}"))
        self.filter = capture_filter(station_mac)
        self.output = folder/"ethernet.pcapng"
        self.log = folder/"dumpcap.stderr"
        self.drops = None
        self.continuous = False

    def __enter__(self):
        from hotspot_capture import capture_index
        binary = Path("C:/Program Files/Wireshark/dumpcap.exe")
        interface = capture_index(binary, self.guid)
        with self.log.open("xb") as err:
            self.clocks = {}
            self.stamp("recorder_start")
            self.proc = subprocess.Popen(
                [str(binary), "-i", interface, "-s", "0", "-f", self.filter, "-a", "duration:480",
                 "-w", str(self.output)], stderr=err, stdout=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        deadline = time.monotonic() + 10
        while self.alive() and time.monotonic() < deadline:
            if self.output.is_file() and b"File:" in self.log.read_bytes():
                self.ready_at = self.stamp("ready")
                return self
            time.sleep(.05)
        self.close()
        raise ValueError("Ethernet capture did not acknowledge readiness")

    def stamp(self, phase):
        wall = time.time()
        self.clocks[phase] = [wall, time.monotonic()]
        return wall

    def alive(self):
        return self.proc.poll() is None

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.send_signal(signal.CTRL_BREAK_EVENT)
                self.proc.wait(10)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
                self.proc.wait(5)
                return
        rows = re.findall(rb"Packets received/dropped on interface [^\r\n]*?: (\d+)/(\d+) ", self.log.read_bytes())
        if len(rows) == 1 and self.proc.returncode == 0:
            self.drops = int(rows[0][1])

    def __exit__(self, kind, value, trace):
        from hotspot_capture import process_interval
        live = self.alive()
        self.close()
        self.stamp("recorder_stopped")
        self.process_wall = process_interval(self.proc)
        self.continuous = live and self.drops is not None


def database(root):
    return sqlite3.connect((root/LEDGER).as_uri()+"?mode=rw", uri=True)


def init(root):
    for name in (*CLOSED, LEDGER, pc.LEDGER):
        if (root/name).exists():
            raise ValueError("campaign directory already allocated")
    with (root/LEDGER).open("xb"):
        pass
    with closing(database(root)) as db, db:
        db.execute("CREATE TABLE campaign(id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO campaign VALUES (?)", ("074-"+str(uuid.uuid4()),))
        db.execute(f"""CREATE TABLE cases(name TEXT PRIMARY KEY CHECK(name = '{CASE}'),
                   manifest TEXT NOT NULL, reserved REAL NOT NULL)""")


def permitted(db):
    if db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]:
        raise ValueError("the single #074 admission is spent")


def reserve(root, manifest):
    with closing(database(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        if cid != manifest["campaign"] or manifest["case"] != CASE:
            raise ValueError("wrong campaign or case")
        permitted(db)
        db.execute("INSERT INTO cases VALUES(?,?,?)", (CASE, local.sha(local.encoded(manifest)), time.time()))


def run(root):
    from hotspot_station import station_checker
    e = root/"ethernet"
    with closing(database(root)) as db:
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        permitted(db)
    cfg = read(e/"app.json")
    if cfg["capture_mode"] != "ethernet-peer" or cfg["board"] is not None:
        raise ValueError("unexpected endpoint policy")
    host = endpoint(cfg)
    credentials = Path(cfg["credentials"])
    if local.sha(credentials.read_bytes()) != cfg["credentials_sha256"]:
        raise ValueError("WLAN credential file changed")
    matched, ids = pc.artifacts(root, PROFILE)
    binding = pc.binding_check(PROFILE, ids["arti_runtime_probe.elf"])
    host_rev, hashes = pc.sources(SOURCES)
    folder = e/CASE
    folder.mkdir()
    manifest = dict(campaign=cid, case=CASE, profile=PROFILE, topology="infrastructure-wlan-to-ethernet-peer",
                    capture_scope="peer-side Ethernet, frames to or from the board station MAC",
                    generator_revision=pc.GENERATOR, archive=pc.ARCHIVE, rust_archive=pc.RUST,
                    requested_mode=pc.MODES[PROFILE], host_revision=host_rev, sources=hashes, artifacts=ids,
                    telemetry_binding=binding, endpoint=str(host), port=cfg["port"],
                    inventory_sha256=local.sha(local.encoded(cfg)))
    save(folder/"manifest.json", manifest)
    peer = ReadyPeer(host, cfg["port"], station_checker(cfg))
    cap = EthernetCapture(cfg["interface_guid"], folder, cfg["station_mac"])
    receipt = dict(case=CASE, manifest_sha256=local.sha(local.encoded(manifest)), terminal_basis=None)
    def frame(_):
        endpoint(cfg)
        if (not cap.alive() or not peer.thread.is_alive() or read(folder/"manifest.json") != manifest
                or read(e/"app.json") != cfg):
            raise ValueError("capture, peer or manifest changed")
        record = host.packed + struct.pack(">H", cfg["port"]) + bytes(52)
        return provision.uart_frame(credentials, record, 0)

    with ExitStack() as board:
        try:
            with cap:
                board.enter_context(local.installation(root, folder, cfg, matched))
                if not cap.alive() or not peer.thread.is_alive():
                    raise ValueError("readiness lost before diagnostic boot")
                receipt["boot"] = cap.stamp("boot")
                until = time.monotonic()+252
                try:
                    args = SimpleNamespace(elf=matched/"arti_runtime_probe.elf", case=CASE,
                                           output=folder/"device.uart")
                    receipt["provision_rc"] = provision.run(
                        args, frame_builder=frame, before_write=lambda _: reserve(root, manifest),
                        deadline_seconds=252, receive_filter=pc.receiver(receipt))
                finally:
                    if receipt["terminal_basis"] is None:
                        time.sleep(max(0, until-time.monotonic()))
                    receipt["terminal"] = cap.stamp("terminal")
                    time.sleep(5)
                    receipt["stopped"] = cap.stamp("tail")
        finally:
            peer.listener.close()
            peer.thread.join(18)
            if peer.thread.is_alive():
                peer.result = {"status": "unconfirmed"}
            save(folder/"peer.json", dict(events=peer.events, result=peer.result, addresses=peer.addresses))
            receipt.update(peer=[e_[0] for e_ in peer.events], capture_ready=getattr(cap, "ready_at", None),
                           continuous=cap.continuous, drops=cap.drops, recorder_clocks=getattr(cap, "clocks", {}),
                           process_wall=getattr(cap, "process_wall", None), capture_filter="ether host <station>")
            for name, key in (("device.uart","uart_sha256"), ("ethernet.pcapng","capture_sha256"),
                              ("peer.json","peer_sha256")):
                if (folder/name).is_file():
                    receipt[key] = local.sha((folder/name).read_bytes())
            save(folder/"receipt.json", receipt)


def receive_points(observation):
    """Byte-specific receive points present, and the first confirmed one."""
    present = [p for p in BYTE_POINTS if observation and p not in observation["missing"]]
    return dict(present=present, first_confirmed=present[0] if present else None)


def reply_acknowledged(timeline):
    """Did the board ever acknowledge the peer's one-byte reply (relative ack >= 2)?"""
    return any(p["sender"] == "board" and p["ack"] >= 2 for p in timeline)


def analyze(root):
    from capture_analysis import decoder
    from results import packets
    p = root/"ethernet"/CASE
    cfg = read(root/"ethernet/app.json")
    m, r, peer = (read(p/n) for n in ("manifest.json", "receipt.json", "peer.json"))
    with closing(database(root)) as db:
        charges = db.execute("SELECT manifest FROM cases").fetchall()
        cid, = db.execute("SELECT id FROM campaign").fetchone()
    if (charges != [(local.sha(local.encoded(m)),)] or m["campaign"] != cid or m["case"] != CASE
            or m["archive"] != pc.ARCHIVE or m["requested_mode"] != 1
            or m["inventory_sha256"] != local.sha(local.encoded(cfg))
            or (m["artifacts"]["arti_runtime_probe.bin"], m["artifacts"]["arti_runtime_probe.elf"]) != pc.EXPECTED[PROFILE]):
        raise ValueError("unmatched case")
    for name, key in (("device.uart","uart_sha256"), ("ethernet.pcapng","capture_sha256"), ("peer.json","peer_sha256")):
        if local.sha((p/name).read_bytes()) != r[key]:
            raise ValueError("receipt mismatch")
    if local.sha(local.encoded(m)) != r["manifest_sha256"]:
        raise ValueError("receipt mismatch")
    raw = (p/"device.uart").read_bytes()
    telemetry = interpret(raw, PROFILE, m["artifacts"]["arti_runtime_probe.elf"])
    timeline, interface_bound = packets(p/"ethernet.pcapng", cfg)
    frames = subprocess.check_output(decoder()+["-r", str(p/"ethernet.pcapng"), "-T", "fields",
                                                "-e", "frame.time_epoch"], stderr=subprocess.DEVNULL, timeout=60).split()
    lan = ipaddress.IPv4Network(cfg["approved_lan"])
    source_in_lan = len(peer["addresses"]) == 1 and ipaddress.IPv4Address(peer["addresses"][0]) in lan
    peer_ok = (peer["result"]["status"] == "completed" and r["peer"] in
               (["ready","accept","validated","request","echo",end,"terminal"] for end in ("eof","reset"))
               and source_in_lan and peer["events"][0][1] <= r["boot"])
    recovery = read(p/"recovery.json") if (p/"recovery.json").is_file() else None
    verdicts = dict(
        image=telemetry["image"], setup=telemetry["setup"], attempted=telemetry["attempted"],
        exchange=telemetry["exchange"], retirement=telemetry["retirement"],
        restoration=telemetry["restoration"], terminal=telemetry["terminal"],
        path=dict(topology=m["topology"], peer_source_in_ethernet_subnet=source_in_lan,
                  station_mac_validated_at_accept="validated" in r["peer"],
                  association="UNVERIFIED", serving_ap_band_bssid="UNVERIFIED"),
        peer=dict(received_request="request" in r["peer"], submitted_echo="echo" in r["peer"],
                  close=[e_ for e_ in r["peer"] if e_ in ("eof","reset")], validated=peer_ok),
        traffic=dict(reservations=len(charges), board_openings=pc.openings(timeline),
                     peer_accepts=r["peer"].count("accept"),
                     reply_acknowledged_by_board=reply_acknowledged(timeline)),
        receive=receive_points(telemetry["sg64"]),
        capture=dict(scope="PEER-SIDE ONLY", interface_bound=interface_bound, continuous=r["continuous"],
                     drops=r["drops"], frames=len(frames), whole_device_coverage="NOT CLAIMED"),
        recovery="PASS" if recovery == dict(boot_elf="1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f",
                                            storage_calls=0, status="PASS") else "UNVERIFIED")
    result = dict(case=CASE, verdicts=verdicts, telemetry=telemetry, packets=timeline,
                  peer_result=peer["result"], recovery=recovery,
                  tail_seconds=r["recorder_clocks"]["tail"][1]-r["recorder_clocks"]["terminal"][1])
    save(p/"analysis.json", result)
    return result


def publish(root, out, closed):
    """Digests and role-only observations. No address, MAC, credential or raw capture."""
    p = root/"ethernet"/CASE
    m, r, a = (read(p/n) for n in ("manifest.json", "receipt.json", "analysis.json"))
    raw = (p/"device.uart").read_bytes()
    clocks = r.get("recorder_clocks", {})
    t = a["telemetry"]
    observation = dict(verdicts=a["verdicts"], controller=t["evidence"], device=t["device"],
                       expected_controller_rc=t["expected_controller_rc"], telemetry_issues=t["issues"],
                       observation=t["sg64"], packets=a["packets"], peer_result=a["peer_result"],
                       peer_events=r["peer"], provision_rc=r.get("provision_rc"), terminal_basis=r["terminal_basis"],
                       recovery=a["recovery"], tail_s=a["tail_seconds"],
                       boot_to_tail_s=clocks["tail"][1]-clocks["boot"][1],
                       stages=[[int(v) for v in hit.groups()] for line in raw.splitlines()
                               if (hit := observe.ROW.fullmatch(line))])
    save(out/"observations.json", {CASE: observation})
    save(out/"manifest.json", dict(
        archive=pc.ARCHIVE, generator_revision=pc.GENERATOR, rust_archive=pc.RUST, profile=PROFILE,
        topology=m["topology"], capture_scope=m["capture_scope"],
        case=dict(application=m["artifacts"]["arti_runtime_probe.bin"], elf=m["artifacts"]["arti_runtime_probe.elf"],
                  requested_mode=m["requested_mode"],
                  evidence={f.name: local.sha(f.read_bytes()) for f in sorted(p.iterdir()) if f.is_file()}),
        host_revision=m["host_revision"], host_sources=m["sources"],
        ledger_074_sha256=local.sha((root/LEDGER).read_bytes()),
        closed_ledgers={f.stem: local.sha(f.read_bytes()) for f in closed},
        observations_sha256=local.sha((out/"observations.json").read_bytes()),
        stage_columns=["slot", "stage", "elapsed_us", "a", "b"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("root", type=Path)
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    s = sub.add_parser("prepare")
    s.add_argument("previous", type=Path)
    s.add_argument("credentials", type=Path)
    sub.add_parser("check")
    sub.add_parser("run")
    sub.add_parser("analyze")
    s = sub.add_parser("publish")
    s.add_argument("output", type=Path)
    s.add_argument("closed", type=Path, nargs="+")
    args = ap.parse_args()
    root = local.private_root(args.root)
    if args.action == "init":
        init(root)
    elif args.action == "prepare":
        cfg = prepare(root, args.previous, args.credentials)
        print("PASS private Ethernet inventory, numeric bind, hotspot adapter down")
    elif args.action == "check":
        cfg = read(root/"ethernet/app.json")
        endpoint(cfg)
        _, ids = pc.artifacts(root, PROFILE)
        print(json.dumps(pc.binding_check(PROFILE, ids["arti_runtime_probe.elf"])))
    elif args.action == "analyze":
        print(json.dumps(analyze(root)["verdicts"], indent=2))
    elif args.action == "publish":
        args.output.mkdir(exist_ok=True)
        publish(root, args.output, args.closed)
    else:
        import msvcrt
        with (root/"runner.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            run(root)
