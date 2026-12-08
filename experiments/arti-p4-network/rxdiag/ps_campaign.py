"""Two single-use #072 power-save reservations: ps-min, then ps-none.

ps-none can be reserved only after the ps-min analysis resolved worker
ownership, verified the C6 mode restoration and completed ordinary recovery.
All runtime material stays in the private root. The closed #058, #062 and #066
ledgers are never opened here.
"""
import argparse
from contextlib import closing, ExitStack
import json
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import time
import uuid
import zipfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import local_campaign as local
import observe
import provision
from campaign import ReadyPeer, read, save
from ps_telemetry import interpret

GENERATOR = "d8ea5c1bc624d20b53101b87a5c08843f1edb074"
ARCHIVE = "0c405e539b2e738c026f58012ace86ea8be4c557849a0d53cf16e788cea826f8"
RUST = "d8493cd6202b29c6839f5f99b7a490c24f70d60224b4a7fc409634997d9ec3d9"  # Reused from #069.
MODES = {"ps-min": 1, "ps-none": 0}
EXPECTED = {
    "ps-min": ("d1b795663461bcf28e65f8fb0508d4c5cb78add1a02d64724795dae839196806",
               "820884e0c5354e22c481e90035bce82d134cf3d3a1081b8e39a5e74d47790730"),
    "ps-none": ("6dec2a1ffcc1141cdd7c5712f24175c4d5e8a53cae18964c9eeaae6fe210a1a7",
                "64a1870e008e2944bf042996dc530a877c75bd9531102724be75e0f699cc0dd3"),
}
LEDGER = "072.sqlite"
CLOSED = ("058.sqlite", "062.sqlite", "066.sqlite")
SOURCES = (*local.HOST_FILES, "rxdiag/ps_campaign.py", "rxdiag/ps_telemetry.py", "rxdiag/campaign.py",
           "rxdiag/peer.py", "rxdiag/observe.py", "rxdiag/setup.ps1", "rxdiag/results.py")


def sources(names=SOURCES):
    base = Path(subprocess.check_output(["git","-C",str(HERE),"rev-parse","--show-toplevel"],
                                        text=True).strip())
    head = subprocess.check_output(["git","-C",str(base),"rev-parse","HEAD"],text=True).strip()
    hashes = {}
    for name in names:
        path = (HERE/name).resolve()
        raw = path.read_bytes()
        blob = subprocess.check_output(["git","-C",str(base),"show",
                                        head+":"+path.relative_to(base).as_posix()])
        if raw.replace(b"\r\n", b"\n") != blob.replace(b"\r\n", b"\n"):
            raise ValueError("uncheckpointed runner source")
        hashes[name] = local.sha(raw)
    return head, hashes


def artifacts(root, case):
    """Extract the review-070 profile after checking archive, manifest and image."""
    from board import layout
    archive = HERE/"review-070/targets.zip"
    meta = read(HERE/"review-070/artifacts.json")
    if local.sha(archive.read_bytes()) != ARCHIVE or meta["archive_sha256"] != ARCHIVE:
        raise ValueError("reviewed archive mismatch")
    profile = meta["profiles"][case]
    ids = profile["files"]
    if (meta.get("generator_revision") != GENERATOR or profile["requested_mode"] != MODES[case]
            or profile["rust_archive_sha256"] != RUST
            or (ids["arti_runtime_probe.bin"], ids["arti_runtime_probe.elf"]) != EXPECTED[case]):
        raise ValueError("profile identity mismatch")
    matched = root/"matched"/case
    matched.mkdir(parents=True, exist_ok=True)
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
    app = (matched/"arti_runtime_probe.bin").read_bytes()
    if app[0xb0:0xd0] != bytes.fromhex(ids["arti_runtime_probe.elf"]):
        raise ValueError("unmatched application and ELF")
    layout(matched)
    return matched, ids


def database(root):
    return sqlite3.connect((root/LEDGER).as_uri()+"?mode=rw", uri=True)


def init(root):
    for name in (*CLOSED, LEDGER):
        if (root/name).exists():
            raise ValueError("campaign directory already allocated")
    with (root/LEDGER).open("xb"):
        pass
    with closing(database(root)) as db, db:
        db.execute("CREATE TABLE campaign(id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO campaign VALUES (?)", ("072-"+str(uuid.uuid4()),))
        db.execute("""CREATE TABLE cases(name TEXT PRIMARY KEY CHECK(name IN ('ps-min','ps-none')),
                   manifest TEXT NOT NULL, reserved REAL NOT NULL)""")
        db.execute("""CREATE TABLE gate(name TEXT PRIMARY KEY CHECK(name = 'ps-min'),
                   analysis TEXT NOT NULL, proceed INTEGER NOT NULL CHECK(proceed IN (0,1)),
                   decided REAL NOT NULL)""")


def permitted(db, case):
    """The case order and, for ps-none, the recorded ps-min progression decision."""
    spent = [r[0] for r in db.execute("SELECT name FROM cases ORDER BY rowid")]
    if spent+[case] != list(EXPECTED)[:len(spent)+1]:
        raise ValueError("wrong order or previously spent reservation")
    if case == "ps-none":
        row = db.execute("SELECT proceed FROM gate WHERE name='ps-min'").fetchone()
        if row != (1,):
            raise ValueError("ps-min did not establish progression")


def reserve(root, manifest):
    with closing(database(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        if cid != manifest["campaign"]:
            raise ValueError("wrong campaign")
        permitted(db, manifest["case"])
        db.execute("INSERT INTO cases VALUES(?,?,?)",
                   (manifest["case"], local.sha(local.encoded(manifest)), time.time()))


def receiver(receipt):
    """The runner's UART filter: allowlisted lines, ordered RAM provisioning,
    and the terminal basis. The stored device.uart holds its return values."""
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
    return receive


def device_lines(case, elf, rc=0):
    """Raw device output of one ordered case, as the firmware prints it."""
    mode = MODES[case]
    boot = ('SG27 {"event":"boot","experiment":"052","board":"waveshare-p4-poe","profile":"c",'
            '"elf_sha256":"%s","flash_bytes":33554432,"psram_bytes":33554432,"cpu_hz":360000000,'
            '"cores":2,"revision":103,"tick_hz":100,"irom_span":1,"drom_span":1,"page_bytes":65536}' % elf)
    events = [("requested",mode),("initial_rc",0),("initial_mode",1),("set_rc",0),("check_rc",0),
              ("check_mode",mode),("exchange_rc",rc),("probe_rc",rc),("retired",1),
              ("restore_set_rc",0),("restore_get_rc",0),("restore_mode",1),("restore",1)]
    lines = [boot, 'SG27 {"event":"ram_storage_rc","value":0}', 'SG27 {"event":"ram_storage_ack","value":1}',
             "SG52 INPUT"]
    for name, value in events:
        if name == "exchange_rc":
            lines += ["SG64 0 22 1 %d 0" % rc, "SG64 END 1 0"]
        lines.append('SG27 {"event":"rx68_%s","value":%d}' % (name, value))
    lines += ['SG27 {"event":"storage_calls","value":0}',
              'SG27 {"event":"result","status":"%s","rc":%d,"alloc_fail":0}' % ("PASS" if rc == 0 else "FAIL", rc)]
    return [v.encode() for v in lines]


def stored(raw_lines):
    receipt = {"terminal_basis": None}
    receive = receiver(receipt)
    kept = [receive(raw) for raw in raw_lines]
    return "\n".join(v for v in kept if v is not None).encode(), receipt


def binding_check(case, elf):
    """Before COM8: the runner's stored transcript binds profile, ELF and terminal result."""
    other_case = next(c for c in EXPECTED if c != case)
    other_elf = EXPECTED[other_case][1]
    good, receipt = stored(device_lines(case, elf))
    r = interpret(good, case, elf)
    if (r["issues"] or r["image"] != "VERIFIED" or r["terminal"] != "MATCH" or r["setup"] != "VERIFIED"
            or receipt["terminal_basis"] != "device-result"):
        raise ValueError("telemetry does not bind the stored transcript")
    if not interpret(good, other_case, elf)["issues"] or interpret(good, case, other_elf)["image"] != "UNVERIFIED":
        raise ValueError("telemetry accepts the other profile or image")
    wrong, _ = stored(device_lines(case, elf)[:-1] + [b'SG27 {"event":"result","status":"FAIL","rc":72,"alloc_fail":0}'])
    if interpret(wrong, case, elf)["terminal"] == "MATCH":
        raise ValueError("telemetry accepts a contradictory terminal result")
    return dict(profile=case, elf=elf, requested_mode=MODES[case], checked=True)


def qualified_inventory(root):
    h = root/"hotspot"
    cfg = read(h/"app.json")
    if cfg["capture_mode"]!="hotspot" or cfg["lease_policy"]!="observed-station" or cfg["board"] is not None:
        raise ValueError("unexpected endpoint policy")
    host,_ = local.endpoint(cfg)
    from capture_analysis import decoder, inspect_export
    sample = root/cfg["sample"]
    qual = inspect_export(sample,cfg)
    interface = subprocess.check_output(decoder()+["-r",str(sample),"-c","1","-T","fields",
                                                  "-e","frame.interface_name"],timeout=8)
    if cfg["interface_guid"].strip("{}").lower().encode() not in interface.lower():
        raise ValueError("unmatched sample interface")
    if (qual["sha256"] != cfg["sample_sha256"] or not qual.get("frames")
            or qual["link_types"] != [1] or any(qual[k] for k in ("filtered","truncated","decode_errors","drops"))):
        raise ValueError("unqualified capture sample")
    return cfg, host


def run(root, case):
    from hotspot_capture import HotspotCapture
    from hotspot_station import station_checker
    h = root/"hotspot"
    with closing(database(root)) as db:
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        permitted(db, case)
    cfg, host = qualified_inventory(root)
    matched, ids = artifacts(root,case)
    binding = binding_check(case, ids["arti_runtime_probe.elf"])
    host_rev, hashes = sources()
    folder = h/case
    folder.mkdir()
    manifest = dict(campaign=cid, case=case, generator_revision=GENERATOR, archive=ARCHIVE,
                    rust_archive=RUST, requested_mode=MODES[case], host_revision=host_rev,
                    sources=hashes, artifacts=ids, telemetry_binding=binding,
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
                    receipt["provision_rc"] = provision.run(
                        args,frame_builder=frame,before_write=lambda _:reserve(root,manifest),
                        deadline_seconds=252,receive_filter=receiver(receipt))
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


def openings(timeline):
    """Distinct TCP streams the board opened (SYN without ACK)."""
    return len({p["stream"] for p in timeline if p["sender"] == "board" and p["flags"] & 0x12 == 0x02})


def analyze(root, case):
    import ipaddress
    from capture_analysis import inspect_export, dimensions
    from hotspot_evidence import association, station_lease
    from results import packets
    p = root/"hotspot"/case
    cfg = read(root/"hotspot/app.json")
    m,r,peer = (read(p/n) for n in ("manifest.json","receipt.json","peer.json"))
    with closing(database(root)) as db:
        charges = db.execute("SELECT manifest FROM cases WHERE name=?", (case,)).fetchall()
        cid, = db.execute("SELECT id FROM campaign").fetchone()
    if (charges != [(local.sha(local.encoded(m)),)] or m["campaign"] != cid or m["case"] != case
            or m["generator_revision"] != GENERATOR or m["archive"] != ARCHIVE
            or m["requested_mode"] != MODES[case] or m["inventory_sha256"] != local.sha(local.encoded(cfg))
            or (m["artifacts"]["arti_runtime_probe.bin"],m["artifacts"]["arti_runtime_probe.elf"]) != EXPECTED[case]):
        raise ValueError("unmatched case")
    for name,key in (("tether.jsonl","tether_sha256"),("device.uart","uart_sha256"),
                     ("hotspot.pcapng","capture_sha256"),("peer.json","peer_sha256")):
        if local.sha((p/name).read_bytes()) != r[key]:
            raise ValueError("receipt mismatch")
    if local.sha(local.encoded(m)) != r["manifest_sha256"]:
        raise ValueError("receipt mismatch")
    raw = (p/"device.uart").read_bytes()
    telemetry = interpret(raw, case, m["artifacts"]["arti_runtime_probe.elf"])
    timeline,interface = packets(p/"hotspot.pcapng",cfg)
    assoc = lease_bound = False
    try:
        witness = station_lease(p)
        lease = witness[0]
        lease_bound = (all(cfg[k]==lease[k] for k in ("station_mac","dhcp_server","bssid"))
                       and all(ipaddress.IPv4Address(ip) in ipaddress.IPv4Network(cfg["approved_lan"])
                               for ip in lease["observed_addresses"]))
        cfg = dict(cfg,**lease)
        assoc = lease_bound and association(p,cfg,r,case,witness)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        pass
    stats = inspect_export(p/"hotspot.pcapng",cfg,m["port"])
    checks = dimensions(stats,dict(cfg,association_verified=assoc,attribution_verified=lease_bound,
                        direction_verified=interface and bool(stats.get("arp") and stats.get("dhcp_tx")
                                                              and stats.get("dhcp_rx"))),r,1)
    peer_ok = (peer["result"]["status"]=="completed" and r["peer"] in
               (["ready","accept","validated","request","echo",end,"terminal"] for end in ("eof","reset"))
               and len(peer["addresses"])==1 and peer["addresses"][0] in cfg.get("observed_addresses",[])
               and peer["events"][0][1] <= r["boot"])
    recovery = read(p/"recovery.json") if (p/"recovery.json").is_file() else None
    verdicts = dict(
        image=telemetry["image"], setup=telemetry["setup"], attempted=telemetry["attempted"],
        exchange=telemetry["exchange"], retirement=telemetry["retirement"],
        restoration=telemetry["restoration"], terminal=telemetry["terminal"],
        capture=dict(recording=checks["recording"], association=checks["association"],
                     coverage=checks["coverage"], policy=checks["policy"]),
        traffic=dict(reservations=len(charges), observed_sessions=stats["sessions"],
                     board_openings=openings(timeline), peer_accepts=checks["accepts"],
                     peer_validated=peer_ok, admissions=checks["admissions"]),
        recovery="PASS" if recovery == dict(boot_elf="1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f",
                                            storage_calls=0, status="PASS") else "UNVERIFIED")
    result = dict(case=case, verdicts=verdicts, telemetry=telemetry, dimensions=checks, packets=timeline,
                  stats=stats, peer_result=peer["result"], recovery=recovery,
                  tail_seconds=r["recorder_clocks"]["tail"][1]-r["recorder_clocks"]["terminal"][1])
    save(p/"analysis.json", result)
    if case == "ps-min":
        decide(root, p/"analysis.json")
    return result


def proceed(analysis):
    """Progression needs every selected verdict and an empty telemetry issue list.
    (#074: the selected verdicts alone could hide an explicit telemetry issue.)"""
    verdicts, issues = analysis["verdicts"], analysis["telemetry"]["issues"]
    return (issues == [] and verdicts["image"] == "VERIFIED" and verdicts["retirement"] == "RESOLVED"
            and verdicts["restoration"] == "VERIFIED" and verdicts["recovery"] == "PASS"
            and verdicts["terminal"] == "MATCH")


def decide(root, path):
    """Record the single ps-min progression decision. It cannot be revised."""
    analysis = read(path)
    with closing(database(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO gate VALUES('ps-min',?,?,?)",
                   (local.sha(path.read_bytes()), int(proceed(analysis)), time.time()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("root",type=Path)
    p.add_argument("action",choices=["init","check",*EXPECTED,"analyze-ps-min","analyze-ps-none"])
    args = p.parse_args()
    root = local.private_root(args.root)
    if args.action == "init":
        init(root)
    elif args.action == "check":
        # Offline readiness: archive, profiles and telemetry bindings. No serial access.
        for case in EXPECTED:
            _, ids = artifacts(root, case)
            print(json.dumps(binding_check(case, ids["arti_runtime_probe.elf"])))
    elif args.action.startswith("analyze-"):
        print(json.dumps(analyze(root,args.action[8:])["verdicts"],indent=2))
    else:
        import msvcrt
        with (root/"runner.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            run(root,args.action)
