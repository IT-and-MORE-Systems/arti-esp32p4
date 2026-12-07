"""One #062 private case per invocation. The closed #058 ledger is read-only."""
import argparse
from contextlib import closing, contextmanager, ExitStack
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from types import SimpleNamespace

from ap_capture import Capture, ConsoleCapture
from channel_fixture import Peer, tls_material
import provision
import replay

HERE = Path(__file__).resolve().parent
LIMITS = {"cold":0, "positive":1, "identity":1, "pending-loss":2, "channel-loss":2,
          "held":2, "linger":2}
ALLOWED = {case: LIMITS[case] for case in ("cold", "identity", "channel-loss", "held", "linger")}
ALLOCATION = {"allocation_id": "062", "maximum": 7, "allowed_cases": ALLOWED}
HOST_FILES = ("local_campaign.py", "board.py", "../arti-p4-state/hardware.py", "provision.py",
              "channel_fixture.py", "hotspot_capture.py", "hotspot_evidence.py", "hotspot_station.py",
              "hotspot_observe.ps1", "hotspot.ps1", "capture_analysis.py", "ap_capture.py", "replay.py")
CANON = json.loads((HERE / "review-055/manifest.json").read_bytes())["members"]
PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))

def sha(data):
    return hashlib.sha256(data).hexdigest()

def private_root(root):
    root = root.resolve(strict=True)
    if subprocess.run(["git","-C",str(root),"rev-parse","--git-dir"], capture_output=True).returncode == 0:
        raise ValueError("private evidence must be outside Git")
    return root

def init(root):
    if (root / "058.sqlite").exists():
        raise ValueError("closed historical campaign directory")
    path = root / "062.sqlite"
    with path.open("xb"):
        pass
    campaign = dict(ALLOCATION, campaign="062-" + str(uuid.uuid4()))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE cases (name TEXT PRIMARY KEY, digest TEXT, legs INTEGER, started REAL)")
        db.execute("CREATE TABLE campaign (id TEXT PRIMARY KEY, allocation BLOB, qualified_cold TEXT)")
        db.execute("INSERT INTO campaign VALUES (?, ?, NULL)", (campaign["campaign"], encoded(ALLOCATION)))
    with (root / "campaign.json").open("xb") as out:
        out.write(encoded(campaign))

@contextmanager
def ledger(root, *, read_only=False):
    mode = "ro" if read_only else "rw"
    historical = (root / "058.sqlite").exists()
    if historical and (not read_only or (root / "062.sqlite").exists()):
        raise ValueError("closed or ambiguous campaign directory")
    path = root / ("058.sqlite" if historical else "062.sqlite")
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db, db:
        yield db

def reserve(root, manifest):
    case = manifest["case"]
    if case not in ALLOWED or manifest["permitted_cases"] != {case: ALLOWED[case]}:
        raise ValueError("unallocated case or incorrect admission count")
    campaign = dict(ALLOCATION, campaign=manifest["campaign"])
    if (any(manifest.get(k) != v for k,v in campaign.items())
            or (root / "campaign.json").read_bytes() != encoded(campaign)):
        raise ValueError("incorrect allocation manifest")
    with ledger(root) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT id, allocation, qualified_cold FROM campaign").fetchone()
        if row[:2] != (manifest["campaign"], encoded(ALLOCATION)):
            raise ValueError("wrong campaign")
        if case != "cold" and not row[2]:
            raise ValueError("cold qualification required")
        used, last = db.execute("SELECT COALESCE(SUM(legs),0), MAX(started) FROM cases").fetchone()
        if used + ALLOWED[case] > ALLOCATION["maximum"] or last and time.time() - last < 15:
            raise ValueError("case budget or backoff")
        db.execute("INSERT INTO cases VALUES(?,?,?,?)",(case, sha(encoded(manifest)), ALLOWED[case], time.time()))

def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()

def endpoint(cfg, *, inspect=True):
    bind = ipaddress.IPv4Address(cfg["host"])
    hotspot = cfg.get("capture_mode") == "hotspot"
    board = ipaddress.IPv4Address(cfg["board"]) if cfg.get("board") is not None else None
    lan = ipaddress.IPv4Network(cfg["approved_lan"])
    if (not any(lan.subnet_of(p) for p in PRIVATE) or bind not in lan
            or board is None and not hotspot or board is not None and board not in lan
            or bind == board or {board,bind} & {lan.network_address, lan.broadcast_address}):
        raise ValueError("unapproved LAN endpoint")
    index = cfg["interface_index"]
    if type(index) is not int or index < 1:
        raise ValueError("invalid interface")
    if inspect:
        script = "$ErrorActionPreference='Stop'\n"
        if hotspot:
            guid = uuid.UUID(cfg["interface_guid"].strip("{}"))
            script += f"""
$a = @(Get-NetAdapter -IncludeHidden | Where-Object ifIndex -eq {index})
$ip = @(Get-NetIPAddress -InterfaceIndex {index} -AddressFamily IPv4 | Where-Object AddressState -eq 'Preferred')
if ($a.Count -ne 1 -or $a[0].Status -ne 'Up' -or
    $a[0].InterfaceDescription -notlike 'Microsoft Wi-Fi Direct Virtual Adapter*' -or
    [guid]$a[0].InterfaceGuid -ne [guid]'{guid}' -or $ip.Count -ne 1 -or
    $ip[0].IPAddress -ne '{bind}' -or $ip[0].PrefixLength -ne {lan.prefixlen}) {{exit 1}}
"""
        else:
            script += f"$a=Get-NetAdapter -Physical | Where-Object ifIndex -eq {index}\n"
        if board is not None:
            script += f"""
$r=Find-NetRoute -RemoteIPAddress '{board}'
if ($a.Status -ne 'Up' -or @($r).Count -ne 2 -or
    $r[0].IPAddress -ne '{bind}' -or $r[0].InterfaceIndex -ne {index} -or
    $r[1].InterfaceIndex -ne {index} -or $r[1].NextHop -ne '0.0.0.0') {{exit 1}}
"""
        result = subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",
            ". ([scriptblock]::Create([Console]::In.ReadToEnd())); exit $LASTEXITCODE"],
            input=script.encode("ascii"), capture_output=True, timeout=8)
        if result.returncode:
            raise ValueError("selected host interface or station route changed")
    return bind, board

def artifacts(folder, case, *, candidate=False):
    ids = {file: sha((folder / file).read_bytes()) for file in
           ("arti_runtime_probe.elf","arti_runtime_probe.bin","sdkconfig")}
    profile = case if case in ("held","linger") else "channel"
    if profile == "channel":
        expected = {key:CANON["channel/" + key] for key in ids}
    else:
        manifest = HERE / ("review-060/artifacts.json" if candidate else "local-artifacts.json")
        expected = json.loads(manifest.read_bytes())["profiles"][profile]["files"]
    app = (folder / "arti_runtime_probe.bin").read_bytes()
    if app[0xb0:0xd0] != bytes.fromhex(ids["arti_runtime_probe.elf"]):
        raise ValueError("unmatched application and ELF")
    if ids != expected:
        raise ValueError("unexpected artifact identity")
    return ids

def receive(line):
    safe = provision.safe_line(line)
    if safe is not None:
        return safe
    pattern = rb'SG27 \{"event":"(stress_(?:due|call|return|release|ack|charged|short|denied|beats|io|native_bytes|native_deferred|close_rc|setup_start|setup_end|setup_rc|ready_at|ready_rc|io_start|submitted|flushed|io_end|io_rc|io_charged|retire_start|wait_enter|wait_exit|quarantine))","value":(-?[0-9]{1,18})\}'
    return line.decode("ascii") if re.fullmatch(pattern, line) else None

def recovery_boot():
    import serial
    from esptool.reset import HardReset
    expected = "1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f"
    port = serial.Serial(port=None, baudrate=115200, timeout=.25)
    port.dtr = port.rts = False
    port.port = "COM8"
    boot = storage = False
    with port:
        port.reset_input_buffer()
        HardReset(port)()
        until = time.monotonic() + 40
        while time.monotonic() < until:
            line = port.read_until(b"\n",2048).strip()
            if not line.startswith(b"SG27 "):
                continue
            try:
                row = json.loads(line[5:])
            except (ValueError,UnicodeError):
                continue
            if row.get("event") == "boot":
                if boot or row.get("experiment") != "049" or row.get("elf_sha256") != expected:
                    raise ValueError("unexpected recovery boot")
                boot = True
            if row.get("event") == "storage_calls":
                storage = boot and row.get("value") == 0
            if row.get("event") == "result":
                if not storage or row.get("status") != "PASS" or row.get("rc") != 0:
                    raise ValueError("recovery boot verification failed")
                return dict(boot_elf=expected, storage_calls=0, status="PASS")
    raise TimeoutError("recovery boot unconfirmed")


def board_step(root, cfg, action, *options):
    cmd = [sys.executable,"-B",str(HERE/"board.py"),action,str(root),
           "--identity-log",cfg["identity_log"],"--guard-reference",cfg["guard_reference"],
           "--recovery",cfg["recovery"],*map(str,options)]
    result = subprocess.run(cmd,capture_output=True,timeout=100)
    if result.returncode:
        raise ValueError("COM8 " + action + " did not verify")


@contextmanager
def installation(root, folder, cfg, matched):
    board_step(root,cfg,"verify" if (root/"guard-before.bin").is_file() else "backup")
    installed = False
    try:
        board_step(root,cfg,"install","--candidate",matched)
        installed = True
        yield
    finally:
        if not installed:
            # The installer might have written the slot before losing acknowledgement.
            try:
                board_step(root,cfg,"verify","--current",matched)
            except ValueError:
                board_step(root,cfg,"verify")  # Unknown image fails closed here.
            else:
                installed = True
        if installed:
            board_step(root,cfg,"recover","--current",matched)
        board_step(root,cfg,"verify")
        (folder/"recovery.json").write_bytes(encoded(recovery_boot()))


def run(root, case, cfg, matched, credentials):
    from capture_analysis import analyze, inspect_export
    if case not in ALLOWED or cfg.get("capture_mode") != "hotspot":
        raise ValueError("case or capture mode outside #062")
    bind, board = endpoint(cfg)
    dynamic = cfg.get("capture_mode") == "hotspot" and cfg.get("lease_policy") == "observed-station"
    if board is None and case != "cold" and not dynamic:
        raise ValueError("observe the board lease before an application case")
    if case != "cold" and not dynamic:
        raise ValueError("identity rejection needs observed-station validation")
    ids = artifacts(matched, case, candidate=True)
    # Bind the short qualification export and inventory before taking any reservation.
    sample = root / cfg["sample"]
    if sha(sample.read_bytes()) != cfg["sample_sha256"]:
        raise ValueError("unmatched observer sample")
    qual = inspect_export(sample, cfg)
    if not qual.get("frames") or not qual["link_types"] or qual["filtered"] or qual["truncated"] or qual["decode_errors"]:
        raise ValueError("sample export is empty, filtered or incomplete")
    with ledger(root) as db:
        campaign = db.execute("SELECT id FROM campaign").fetchone()[0]
        if db.execute("SELECT 1 FROM cases WHERE name=?",(case,)).fetchone():
            raise ValueError("case already reserved")
    folder = (root / "hotspot" if cfg.get("capture_mode") == "hotspot" else root) / case
    if folder.exists():
        folder.rename(folder.with_name(f"{case}-preflight-{time.time_ns()}"))
    folder.mkdir()
    with tempfile.TemporaryDirectory(dir=folder) as work:
        path = Path(work)
        tls_material(path)
        check = None
        if dynamic:
            from hotspot_station import station_checker
            check = station_checker(cfg)
        loss = threading.Event()
        station_lost = None
        if dynamic and case == "channel-loss":
            from hotspot_evidence import observed_departure
            def station_lost(accepted_at):
                return loss.is_set() and observed_departure(folder, cfg["station_mac"], accepted_at)
        peer = Peer(path, case, bind=str(bind), board=str(board) if board else None, duration=465,
                    station_check=check, station_lost=station_lost)
        ownership = ExitStack()
        try:
            manifest = dict(ALLOCATION, campaign=campaign, case=case, fixture="controlled-tor-link-058",
                            fixture_sha256=sha((HERE / "channel_fixture.py").read_bytes()),
                            endpoint=str(bind), port=int.from_bytes(peer.record[4:6],"big"),
                            ed=peer.record[6:38].hex(), rsa=peer.record[38:].hex(), board=cfg.get("board"),
                            interface=cfg["interface_index"], approved_lan=cfg["approved_lan"],
                            permitted_cases={case:ALLOWED[case]}, artifacts=ids,
                            sample_sha256=cfg["sample_sha256"], inventory_sha256=sha(encoded(cfg)))
            if case in ("held","linger"):
                manifest["stress_revision"] = "060"
            if cfg.get("capture_mode") == "hotspot":
                from hotspot_capture import HotspotCapture
                manifest["source_revision"] = subprocess.check_output(
                    ["git","-C",str(HERE),"rev-parse","HEAD"], text=True).strip()
                manifest["host_sources"] = {name:sha((HERE/name).read_bytes()) for name in HOST_FILES}
                manifest.update(topology="windows-mobile-hotspot", interface_guid=cfg["interface_guid"],
                                station_mac=cfg.get("station_mac"), lease_policy=cfg.get("lease_policy"))
            (folder / "manifest.json").write_bytes(encoded(manifest))
            mode = cfg.get("capture_mode","ssh")
            if mode == "hotspot":
                capture = HotspotCapture(cfg["interface_guid"], folder)
            elif mode == "console":
                capture = ConsoleCapture(folder)
            elif mode == "ssh":
                capture = Capture(cfg["ap_alias"], cfg["capture_interface"], folder / "ap.pcap")
            else:
                raise ValueError("unknown capture mode")
            with capture:
                endpoint(cfg)
                reserve(root, manifest)
                ownership.enter_context(installation(root, folder, cfg, matched))
                def frame(_):
                    endpoint(cfg)
                    if (folder / "manifest.json").read_bytes() != encoded(manifest) or not capture.alive():
                        raise ValueError("private binding or capture lost")
                    return provision.uart_frame(credentials, peer.record, provision.CASES.get(case, 0))
                def admission(_):
                    with ledger(root) as db:
                        charged = db.execute("SELECT digest,legs FROM cases WHERE name=?", (case,)).fetchone()
                    if charged != (sha(encoded(manifest)), LIMITS[case]):
                        raise ValueError("unmatched local reservation")
                stage = 0
                terminal_basis = None
                def checked_line(raw):
                    nonlocal stage, terminal_basis
                    line = receive(raw)
                    if line and line.startswith('{"boot_elf"'):
                        stage = 1
                    if line and line.startswith("SG27 "):
                        event = json.loads(line[5:])
                        if event == {"event":"station_loss_observed","value":1}:
                            loss.set()
                        if event == {"event":"ram_storage_rc","value":0} and stage == 1:
                            stage = 2
                        if event == {"event":"ram_storage_ack","value":1} and stage == 2:
                            stage = 3
                    if line and line.startswith('{"event": "result"') and stage == 3:
                        terminal_basis = "device-result"
                    if line == "SG52 INPUT" and stage != 3:
                        raise ValueError("out-of-order provisioning acknowledgement")
                    return line
                args = SimpleNamespace(elf=matched / "arti_runtime_probe.elf", case=case, output=folder/"device.uart")
                if not capture.alive():
                    raise ValueError("capture ended before provisioning boot")
                stamp = capture.stamp if hasattr(capture, "stamp") else lambda phase: time.time()
                started = stamp("boot")
                watchdog_end = time.monotonic() + 252
                try:
                    rc = provision.run(args, frame_builder=frame, before_write=admission,
                                       deadline_seconds=252, receive_filter=checked_line)
                except Exception:
                    # No terminal acknowledgement. Cover the remaining device watchdog window.
                    time.sleep(max(0, watchdog_end - time.monotonic()))
                    raise
                finally:
                    terminal = stamp("terminal")
                    time.sleep(5)
                    tail_end = stamp("tail")
            receipt = dict(manifest_sha256=sha(encoded(manifest)), uart_sha256=sha(args.output.read_bytes()), case=case,
                           capture_sha256=sha(capture.output.read_bytes()) if capture.output.is_file() else None,
                           continuous=capture.continuous, drops=capture.drops,
                           capture_ready=capture.ready_at, boot=started, terminal=terminal,
                           stopped=tail_end, peer=peer.events)
            if cfg.get("capture_mode") == "hotspot":
                receipt["terminal_basis"] = terminal_basis
                receipt["recorder_clocks"] = capture.clocks
                receipt["process_wall"] = capture.process_wall
                receipt["accepted_addresses"] = peer.station_addresses
                receipt["tether_sha256"] = sha((folder / "tether.jsonl").read_bytes())
            (folder / "receipt.json").write_bytes(encoded(receipt))
            if rc:
                raise ValueError("device failure or deadline; inspect terminal evidence before recovery")
        finally:
            already_failed = sys.exc_info()[0] is not None
            try:
                peer.finish()
            except ValueError:
                if not already_failed:
                    raise
            finally:
                try:
                    peer_bytes = encoded(dict(events=peer.events,errors=peer.errors,timings=peer.timings))
                    (folder/"peer.json").write_bytes(peer_bytes)
                    if (folder/"receipt.json").exists():
                        receipt["peer_sha256"] = sha(peer_bytes)
                        final_receipt = folder/"receipt.tmp"
                        final_receipt.write_bytes(encoded(receipt))
                        final_receipt.replace(folder/"receipt.json")
                finally:
                    ownership.close()
        raw = args.output.read_bytes()
        rows = [json.loads(v.removeprefix(b"SG27 ")) for v in raw.splitlines() if v.startswith((b"{",b"SG27 {"))]
        replay.validate(matched, raw, case)
        if case not in ("held","linger"):
            for name in ("rx_peak_bytes","tx_peak_bytes"):
                if sum(v.get("event") == name for v in rows) != LIMITS[case]:
                    raise ValueError("missing canonical queue measurements")
    if case == "cold":
        checks = analyze(root,case,cfg,matched)["dimensions"]
        if (any(checks[k] != "PASS" for k in ("application","coverage","recording","association","policy"))
                or checks["observed"] != 0 or checks["peer_corroboration"] != "MATCH"):
            raise ValueError("cold recording, station or application prerequisite failed")
        with ledger(root) as db:
            db.execute("UPDATE campaign SET qualified_cold=? WHERE id=?",
                       (sha((folder / "receipt.json").read_bytes()), campaign))
    print("PASS device and peer",case)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    sub = parser.add_subparsers(dest="action",required=True)
    sub.add_parser("init")
    run_cmd = sub.add_parser("run")
    run_cmd.add_argument("case",choices=ALLOWED)
    run_cmd.add_argument("inventory",type=Path)
    run_cmd.add_argument("matched",type=Path)
    run_cmd.add_argument("credentials",type=Path)
    a = parser.parse_args()
    root = private_root(a.root)
    if a.action == "init":
        init(root)
    else:
        # Windows releases the file lock if the process exits. Reservations remain spent.
        import msvcrt
        with (root / "runner.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            run(root, a.case, json.loads(a.inventory.read_bytes()), a.matched, a.credentials)

if __name__ == "__main__":
    main()
