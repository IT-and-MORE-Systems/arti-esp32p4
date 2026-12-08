"""#076: the open #062 cases B (held), C (linger) and D (channel-loss) over the
infrastructure WLAN path that passed in #074.

This extends the #074 runner (infra_campaign) without changing it: the same
Ethernet adapter and endpoint checks, the same peer-side Ethernet recorder, the
same COM8 installation and #049 recovery. The cases use their archived #060
(held, linger) and #055 (channel) images unchanged, the existing controlled
fixture (channel_fixture.Peer) and the existing matched replay (replay.validate).
The images predate the #070 Hosted RPC lifetime correction.

Ledger: a separate 076.sqlite. At most six admissions, two per case, one
attempt per case, in the order held, linger, channel-loss. Both admissions of a
case are reserved together, atomically, directly before the RAM-only
provisioning frame. Stop rules:
  * any runner exception, recovery, identity or Guard failure halts the campaign;
  * a failed preparation echo in held or linger halts the campaign;
  * a case that fails after its preparation echo is recorded and the next case
    may run.

channel-loss: the hotspot tether witness does not exist on this path. The
fixture releases the first leg on the device event station_loss_observed or on
a real EOF. Independent departure is UNAVAILABLE.

The capture is PEER-SIDE ONLY. No whole-device or no-leak claim.
"""
import argparse
from contextlib import closing, ExitStack
import ipaddress
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from types import SimpleNamespace

import infra_campaign as ic
import ps_campaign as pc
from ps_campaign import local, provision, read, save

HERE = pc.HERE
LEDGER = "076.sqlite"
CLOSED = ("058.sqlite", "062.sqlite", "066.sqlite", "072.sqlite", "074.sqlite")
ORDER = ("held", "linger", "channel-loss")
LEGS = 2
MAXIMUM = 6
SOURCES = (*ic.SOURCES, "rxdiag/infra_cases.py", "channel_fixture.py", "replay.py")
# Archived images, unchanged since #062. Application digests are fixed by #076.
IMAGES = {
    "held": ("review-060/targets.zip", "dfc737490420a527ad73dc404a2518c931da91c0ae6e4b239b29d6b8a3e75dba", "held",
             "aba38b79fbc535d471b78e4fe1dfe2daab47c408ea61bd6b21a15212c45d6aad",
             "ffe9e0f7aec412ad769af0b3762c6e0a57f834faa5c7aaf44d5db624c1c6be8f"),
    "linger": ("review-060/targets.zip", "dfc737490420a527ad73dc404a2518c931da91c0ae6e4b239b29d6b8a3e75dba", "linger",
               "3b6eaddc171d58395d3a589dc5784ccacf31c426e2d6a8dffc4382aabc48b7f8",
               "60a3636c7e0ba2a7c72d200e7eeb43d509b008be14499cb5fad438c6cbb58a91"),
    "channel-loss": ("review-055/targets.zip", "55c4c60fb0d70bc3e3db02818331f7382841a220a3becdc81002fe076775ada5",
                     "channel", "7205513893f128789243d7b5bb11eb60978e54ac74305a3fec24dcb6a0e0af11",
                     "6266bc5d5d350a4a56a2dd6dc04df953871755dd2f6f412cc24c93290b3ab525"),
}
MEMBERS = ("arti_runtime_probe.bin", "arti_runtime_probe.elf", "sdkconfig",
           "flasher_args.json", "bootloader/bootloader.bin", "partition_table/partition-table.bin")
RECOVERED = dict(boot_elf="1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f",
                 storage_calls=0, status="PASS")


# ---------------------------------------------------------------- ledger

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
        db.execute("INSERT INTO campaign VALUES (?)", ("076-"+str(uuid.uuid4()),))
        names = ",".join(f"'{c}'" for c in ORDER)
        db.execute(f"""CREATE TABLE cases(name TEXT PRIMARY KEY CHECK(name IN ({names})),
                   manifest TEXT NOT NULL, legs INTEGER NOT NULL CHECK(legs = {LEGS}), reserved REAL NOT NULL)""")
        db.execute("""CREATE TABLE outcomes(name TEXT PRIMARY KEY REFERENCES cases(name),
                   recovered INTEGER NOT NULL, prepared INTEGER, recorded REAL NOT NULL)""")
        db.execute("CREATE TABLE halts(reason TEXT NOT NULL, recorded REAL NOT NULL)")


def permitted(db, case):
    """Raise unless `case` is the next case and its two admissions fit."""
    if case not in ORDER:
        raise ValueError("case outside #076")
    if db.execute("SELECT COUNT(*) FROM halts").fetchone()[0]:
        raise ValueError("campaign halted by a stop rule")
    reserved = [n for n, in db.execute("SELECT name FROM cases")]
    if case in reserved:
        raise ValueError("case already attempted")
    earlier = ORDER[:ORDER.index(case)]
    concluded = {n for n, in db.execute("SELECT name FROM outcomes")}
    if reserved != [c for c in earlier] or any(c not in concluded for c in earlier):
        raise ValueError("case order: earlier cases must be attempted and concluded first")
    used, = db.execute("SELECT COALESCE(SUM(legs),0) FROM cases").fetchone()
    if used + LEGS > MAXIMUM:
        raise ValueError("admission budget exhausted")


def reserve(root, manifest):
    """Both admissions of one case, atomically."""
    with closing(database(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        if cid != manifest["campaign"]:
            raise ValueError("wrong campaign")
        permitted(db, manifest["case"])
        db.execute("INSERT INTO cases VALUES(?,?,?,?)",
                   (manifest["case"], local.sha(local.encoded(manifest)), LEGS, time.time()))


def halt(root, reason):
    with closing(database(root)) as db, db:
        db.execute("INSERT INTO halts VALUES(?,?)", (reason, time.time()))


def conclude(root, case, recovered, prepared):
    """Record the case outcome and apply the stop rules. Returns the halt reason or None."""
    with closing(database(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM cases WHERE name=?", (case,)).fetchone():
            raise ValueError("outcome without reservation")
        db.execute("INSERT INTO outcomes VALUES(?,?,?,?)",
                   (case, int(bool(recovered)), None if prepared is None else int(bool(prepared)), time.time()))
        reason = None
        if not recovered:
            reason = f"{case}: recovery, identity or Guard verification failed"
        elif case in ("held", "linger") and not prepared:
            reason = f"{case}: preparation echo failed"
        if reason:
            db.execute("INSERT INTO halts VALUES(?,?)", (reason, time.time()))
        return reason


# ---------------------------------------------------------------- images

def images(root, case):
    """Extract one archived image after checking archive, member and embedded ELF identity."""
    archive, archive_sha, profile, app_sha, elf_sha = IMAGES[case]
    data = (HERE/archive).read_bytes()
    if local.sha(data) != archive_sha:
        raise ValueError("archive identity mismatch")
    matched = root/"matched"/case
    matched.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(HERE/archive) as z:
        for name in MEMBERS:
            member = z.read(profile+"/"+name)
            dest = matched/name
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(member)
            if dest.read_bytes() != member:
                raise ValueError("matched directory differs from archive")
    return matched, check_image(matched, case)


def check_image(matched, case):
    from board import layout
    _, _, _, app_sha, elf_sha = IMAGES[case]
    app = (matched/"arti_runtime_probe.bin").read_bytes()
    elf = local.sha((matched/"arti_runtime_probe.elf").read_bytes())
    if local.sha(app) != app_sha or elf != elf_sha:
        raise ValueError("unexpected application or ELF identity")
    if app[0xb0:0xd0] != bytes.fromhex(elf):
        raise ValueError("embedded ELF identity mismatch")
    ids = local.artifacts(matched, case, candidate=True)  # #060 / #055 manifests
    layout(matched)
    return ids


# ---------------------------------------------------------------- run

def release_condition(loss):
    """channel-loss first-leg release: the device's station_loss_observed event.
    A real EOF releases the leg inside the fixture independently of this."""
    return lambda accepted_at: loss.is_set()


def receiver(receipt, loss):
    base = pc.receiver(receipt)
    def receive(raw):
        line = base(raw)
        if line and line.startswith("SG27 ") and json.loads(line[5:]) == {"event": "station_loss_observed", "value": 1}:
            loss.set()
        return line
    return receive


def prepare(root, previous):
    """The #076 inventory from the #074 inventory and the live adapter."""
    old = read(previous/"ethernet/app.json")
    cfg = dict(old, **ic.adapter())
    if cfg != old:
        raise ValueError("Ethernet interface, address or subnet changed since #074")
    if local.sha(Path(cfg["credentials"]).read_bytes()) != cfg["credentials_sha256"]:
        raise ValueError("WLAN credential file changed")
    (root/"ethernet").mkdir(exist_ok=True)
    save(root/"ethernet/app.json", cfg)
    return cfg


def device_events(raw):
    """Ordered (event, value) pairs of the stored UART. Lenient, for reporting."""
    rows = []
    for line in raw.splitlines():
        if line.startswith(b"SG27 {") or line.startswith(b"{"):
            try:
                row = json.loads(line.removeprefix(b"SG27 "))
            except ValueError:
                continue
            if "boot_elf" in row:
                rows.append(("boot_elf", row["boot_elf"]))
            elif row.get("event") == "result":
                rows.append(("result", (row.get("status"), row.get("rc"))))
            elif "event" in row and "value" in row:
                rows.append((row["event"], row["value"]))
    return rows


def prepared_from(case, events, peer_events):
    if case not in ("held", "linger"):
        return None
    return ("stress_ready_rc", 0) in events and "prepared" in peer_events


def run(root, case):
    from channel_fixture import Peer, tls_material
    from hotspot_station import station_checker
    e = root/"ethernet"
    with closing(database(root)) as db:
        cid, = db.execute("SELECT id FROM campaign").fetchone()
        permitted(db, case)
    cfg = read(e/"app.json")
    if cfg["capture_mode"] != "ethernet-peer" or cfg["board"] is not None:
        raise ValueError("unexpected endpoint policy")
    host = ic.endpoint(cfg)
    credentials = Path(cfg["credentials"])
    if local.sha(credentials.read_bytes()) != cfg["credentials_sha256"]:
        raise ValueError("WLAN credential file changed")
    matched, ids = images(root, case)
    host_rev, hashes = pc.sources(SOURCES)
    folder = e/case
    folder.mkdir()
    receipt = dict(case=case, terminal_basis=None)
    loss = threading.Event()
    with tempfile.TemporaryDirectory(dir=folder) as work:
        path = Path(work)
        tls_material(path)
        peer = Peer(path, case, bind=str(host), board=None, duration=465, station_check=station_checker(cfg),
                    station_lost=release_condition(loss) if case == "channel-loss" else None)
        port = int.from_bytes(peer.record[4:6], "big")
        manifest = dict(campaign=cid, case=case, admissions=LEGS, topology="infrastructure-wlan-to-ethernet-peer",
                        capture_scope="peer-side Ethernet, frames to or from the board station MAC",
                        fixture="controlled-tor-link-058", artifacts=ids, image_archive=IMAGES[case][1],
                        limit="images predate the #070 Hosted RPC lifetime correction",
                        release_condition=("device station_loss_observed or real EOF; independent departure UNAVAILABLE"
                                           if case == "channel-loss" else None),
                        host_revision=host_rev, sources=hashes, endpoint=str(host), port=port,
                        inventory_sha256=local.sha(local.encoded(cfg)))
        save(folder/"manifest.json", manifest)
        receipt["manifest_sha256"] = local.sha(local.encoded(manifest))
        cap = ic.EthernetCapture(cfg["interface_guid"], folder, cfg["station_mac"])
        def frame(_):
            ic.endpoint(cfg)
            if (not cap.alive() or not peer.worker.is_alive() or read(folder/"manifest.json") != manifest
                    or read(e/"app.json") != cfg):
                raise ValueError("capture, peer or manifest changed")
            return provision.uart_frame(credentials, peer.record, provision.CASES.get(case, 0))
        try:
            with ExitStack() as board:
                try:
                    with cap:
                        board.enter_context(local.installation(root, folder, cfg, matched))
                        if not cap.alive() or not peer.worker.is_alive():
                            raise ValueError("readiness lost before diagnostic boot")
                        receipt["boot"] = cap.stamp("boot")
                        until = time.monotonic()+252
                        try:
                            args = SimpleNamespace(elf=matched/"arti_runtime_probe.elf", case=case,
                                                   output=folder/"device.uart")
                            receipt["provision_rc"] = provision.run(
                                args, frame_builder=frame, before_write=lambda _: reserve(root, manifest),
                                deadline_seconds=252, receive_filter=receiver(receipt, loss))
                        finally:
                            if receipt["terminal_basis"] is None:
                                time.sleep(max(0, until-time.monotonic()))
                            receipt["terminal"] = cap.stamp("terminal")
                            time.sleep(5)
                            receipt["stopped"] = cap.stamp("tail")
                finally:
                    try:
                        peer.finish()
                    except ValueError as exc:
                        receipt["peer_error"] = str(exc)
                    save(folder/"peer.json", dict(events=peer.events, errors=peer.errors, timings=peer.timings,
                                                  addresses=peer.station_addresses))
                    receipt.update(peer=peer.events, capture_ready=getattr(cap, "ready_at", None),
                                   continuous=cap.continuous, drops=cap.drops,
                                   recorder_clocks=getattr(cap, "clocks", {}),
                                   process_wall=getattr(cap, "process_wall", None),
                                   capture_filter="ether host <station>")
                    for name, key in (("device.uart", "uart_sha256"), ("ethernet.pcapng", "capture_sha256"),
                                      ("peer.json", "peer_sha256")):
                        if (folder/name).is_file():
                            receipt[key] = local.sha((folder/name).read_bytes())
                    save(folder/"receipt.json", receipt)
        except Exception as exc:
            halt(root, f"{case}: runner stopped ({type(exc).__name__}: {exc})")
            raise
    with closing(database(root)) as db:
        spent = db.execute("SELECT 1 FROM cases WHERE name=?", (case,)).fetchone()
    if not spent:
        halt(root, f"{case}: no reservation was taken")
        raise ValueError("case ended before its reservation")
    recovery = read(folder/"recovery.json") if (folder/"recovery.json").is_file() else None
    events = device_events((folder/"device.uart").read_bytes())
    reason = conclude(root, case, recovery == RECOVERED, prepared_from(case, events, receipt["peer"]))
    return reason


# ---------------------------------------------------------------- analysis

def first(events, name, index=0):
    values = [v for k, v in events if k == name]
    return values[index] if len(values) > index else None


def all_of(events, name):
    return [v for k, v in events if k == name]


def stress_metrics(case, ev):
    d = lambda a, b: None if a is None or b is None else b - a
    io_start, io_end = first(ev, "stress_io_start"), first(ev, "stress_io_end")
    m = dict(tcp_setup_us=d(first(ev, "stress_setup_start"), first(ev, "stress_setup_end")),
             setup_rc=first(ev, "stress_setup_rc"), ready_rc=first(ev, "stress_ready_rc"),
             preparation_echo_us=d(first(ev, "stress_setup_end"), first(ev, "stress_ready_at")),
             cancellation_return_us=d(first(ev, "stress_call"), first(ev, "stress_return")),
             due_to_return_us=d(first(ev, "stress_due"), first(ev, "stress_return")),
             return_bound_us=500000, heartbeat_max_us=first(ev, "heartbeat_max_us"),
             heartbeat_beats=first(ev, "stress_beats"),
             unrelated_echo_us=d(io_start, io_end), unrelated_echo_bound_us=450000,
             unrelated_echo_rc=first(ev, "stress_io_rc"),
             unrelated_echo_within_bound=None if d(io_start, io_end) is None else d(io_start, io_end) <= 450000,
             retire_us=first(ev, "retire_us"), owned_workers=first(ev, "owned_workers"),
             short_wait_rc=first(ev, "stress_short"), readmission_denied=first(ev, "stress_denied"),
             charged=first(ev, "stress_charged"))
    if case == "linger":
        m.update(wait_enter=first(ev, "stress_wait_enter") is not None,
                 wait_us=d(first(ev, "stress_wait_enter"), first(ev, "stress_wait_exit")),
                 native_bytes=first(ev, "stress_native_bytes"), native_deferred=first(ev, "stress_native_deferred"),
                 close_rc=first(ev, "stress_close_rc"))
    return m


def channel_metrics(ev, peer_events):
    split = next((i for i, (k, _) in enumerate(ev) if k == "station_reconnected"), None)
    legs_ev = [ev, []] if split is None else [ev[:split+1], ev[split+1:]]
    peer_legs, cur = [], None
    for name in peer_events:
        if name == "accept":
            cur = []
            peer_legs.append(cur)
        elif cur is not None:
            cur.append(name)
    legs = []
    for i, part in enumerate(legs_ev):
        p = peer_legs[i] if i < len(peer_legs) else None
        leg = dict(tcp_us=first(part, "tcp_us"), tls_us=first(part, "tls_us"), tls_version=first(part, "tls_version"),
                   tls_certificate=first(part, "tls_certificate"), link_progress=all_of(part, "link_progress"),
                   certs_verified=first(part, "certs_verified"), link_version=first(part, "link_version"),
                   authenticated_us=first(part, "CHANNEL_AUTHENTICATED"),
                   heartbeat_max_us=first(part, "heartbeat_max_us"), retire_us=first(part, "retire_us"),
                   owned_workers=first(part, "owned_workers"),
                   peer_accepted=p is not None, peer_certificates_offered=bool(p) and "offered" in p,
                   peer_netinfo=bool(p) and "netinfo" in p, peer_close=[x for x in (p or []) if x.startswith("closed")])
        steps = [("TCP", leg["tcp_us"] is not None), ("TLS", leg["tls_us"] is not None),
                 ("VERSIONS/certificates offered by peer", leg["peer_certificates_offered"]),
                 ("certificates verified", leg["certs_verified"] == 1),
                 ("authenticated", leg["authenticated_us"] is not None), ("NETINFO at peer", leg["peer_netinfo"])]
        leg["first_missing_step"] = next((s for s, ok in steps if not ok), None)
        legs.append(leg)
    loss = dict(requested=first(ev, "channel_loss_requested"), result=first(ev, "loss_result"),
                bits=first(ev, "loss_bits"), call_to_return_us=first(ev, "loss_call_to_return_us"),
                event_to_return_us=first(ev, "loss_event_to_return_us"),
                station_loss_observed=first(ev, "station_loss_observed"),
                station_reconnected=first(ev, "station_reconnected"),
                independent_departure="UNAVAILABLE",
                first_leg_release=next((x for x in (peer_legs[0] if peer_legs else []) if x.startswith("closed")), None))
    return dict(legs=legs, loss=loss)


def verdict(case, replay_ok, peer_ok, terminal, events, prepared):
    if terminal is None:
        return "INCONCLUSIVE"
    if case == "linger" and ("stress_wait_enter" not in {k for k, _ in events}):
        return "NOT_STIMULATED"
    if replay_ok and peer_ok and terminal == ("PASS", 0):
        return "PASS"
    return "FAIL"


def analyze(root, case):
    import replay
    from channel_fixture import complete_events
    from results import packets
    p = root/"ethernet"/case
    cfg = read(root/"ethernet/app.json")
    m, r, peer = (read(p/n) for n in ("manifest.json", "receipt.json", "peer.json"))
    with closing(database(root)) as db:
        charge = db.execute("SELECT manifest, legs FROM cases WHERE name=?", (case,)).fetchone()
        outcome = db.execute("SELECT recovered, prepared FROM outcomes WHERE name=?", (case,)).fetchone()
        cid, = db.execute("SELECT id FROM campaign").fetchone()
    if charge != (local.sha(local.encoded(m)), LEGS) or m["campaign"] != cid or m["case"] != case:
        raise ValueError("unmatched case")
    for name, key in (("device.uart", "uart_sha256"), ("ethernet.pcapng", "capture_sha256"), ("peer.json", "peer_sha256")):
        if local.sha((p/name).read_bytes()) != r[key]:
            raise ValueError("receipt mismatch")
    matched = root/"matched"/case
    if check_image(matched, case) != m["artifacts"]:
        raise ValueError("image changed")
    raw = (p/"device.uart").read_bytes()
    events = device_events(raw)
    try:
        replay.validate(matched, raw, case)
        replay_result = "PASS"
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        replay_result = "FAIL: " + str(exc)
    observed_schema = None
    if replay_result != "PASS" and case == "channel-loss":
        # A failed transcript may still be a complete, known early-failure sequence.
        for schema in ("early-tcp-error", "early-tls-deadline", "early-link-deadline", "channel-loss-timeout"):
            try:
                observed_schema = (schema, replay.validate(matched, raw, schema)["outcome"])
                break
            except (ValueError, KeyError, IndexError, TypeError):
                pass
    peer_ok = not peer["errors"] and complete_events(case, peer["events"])
    terminal = first(events, "result")
    terminal = tuple(terminal) if terminal is not None and r["terminal_basis"] == "device-result" else None
    prepared = prepared_from(case, events, peer["events"])
    timeline, bound = packets(p/"ethernet.pcapng", dict(cfg, port=m["port"]))
    from capture_analysis import decoder
    frames = subprocess.check_output(decoder()+["-r", str(p/"ethernet.pcapng"), "-T", "fields",
                                                "-e", "frame.time_epoch"], stderr=subprocess.DEVNULL, timeout=60).split()
    lan = ipaddress.IPv4Network(cfg["approved_lan"])
    streams = sorted({x["stream"] for x in timeline})
    handshakes = []
    for s in streams:
        flow = [x for x in timeline if x["stream"] == s]
        syn = next((x["ms"] for x in flow if x["sender"] == "board" and x["flags"] & 0x12 == 0x02), None)
        ack = next((x["ms"] for x in flow if x["sender"] == "board" and x["flags"] == 0x10 and x["seq"] == 1), None)
        handshakes.append(dict(stream_index=streams.index(s), syn_ms=syn,
                               board_handshake_ack_ms=ack, handshake_ms=None if syn is None or ack is None else ack-syn,
                               peer_synacks=sum(1 for x in flow if x["sender"] == "peer" and x["flags"] & 0x12 == 0x12),
                               board_syns=sum(1 for x in flow if x["sender"] == "board" and x["flags"] & 0x12 == 0x02)))
    recovery = read(p/"recovery.json") if (p/"recovery.json").is_file() else None
    result = dict(
        case=case, verdict=verdict(case, replay_result == "PASS", peer_ok, terminal, events, prepared),
        device=dict(terminal=terminal, replay=replay_result, observed_schema=observed_schema),
        prepared=prepared, peer=dict(events=peer["events"], errors=peer["errors"], complete=peer_ok,
                                     sources_in_ethernet_subnet=all(ipaddress.IPv4Address(a) in lan
                                                                    for a in peer["addresses"])),
        traffic=dict(reserved=charge[1], board_openings=pc.openings(timeline),
                     peer_accepts=peer["events"].count("accept")),
        handshakes=handshakes, packets=[{k: v for k, v in x.items()} for x in timeline],
        metrics=(stress_metrics(case, events) if case != "channel-loss" else channel_metrics(events, peer["events"])),
        capture=dict(scope="PEER-SIDE ONLY", interface_bound=bound, continuous=r["continuous"], drops=r["drops"],
                     frames=len(frames), whole_device_coverage="NOT CLAIMED"),
        path=dict(association="UNVERIFIED", serving_ap_band_bssid="UNVERIFIED"),
        recovery="PASS" if recovery == RECOVERED else "UNVERIFIED",
        outcome=dict(recovered=bool(outcome[0]), prepared=outcome[1]) if outcome else None,
        tail_s=r["recorder_clocks"]["tail"][1]-r["recorder_clocks"]["terminal"][1],
        boot_to_tail_s=r["recorder_clocks"]["tail"][1]-r["recorder_clocks"]["boot"][1])
    save(p/"analysis.json", result)
    return result


def publish(root, out, closed):
    """Digests and role-only observations. No address, port, MAC, credential or raw capture."""
    observations, cases = {}, {}
    for case in ORDER:
        p = root/"ethernet"/case
        if not (p/"analysis.json").is_file():
            continue
        a, m = read(p/"analysis.json"), read(p/"manifest.json")
        observations[case] = {k: v for k, v in a.items() if k != "case"}
        cases[case] = dict(application=m["artifacts"]["arti_runtime_probe.bin"],
                           elf=m["artifacts"]["arti_runtime_probe.elf"], image_archive=m["image_archive"],
                           host_revision=m["host_revision"], release_condition=m["release_condition"],
                           evidence={f.name: local.sha(f.read_bytes()) for f in sorted(p.iterdir()) if f.is_file()})
    with closing(sqlite3.connect((root/LEDGER).as_uri()+"?mode=ro", uri=True)) as db:
        ledger = dict(reserved=[dict(case=n, legs=l) for n, l in db.execute("SELECT name, legs FROM cases ORDER BY reserved")],
                      outcomes=[dict(case=n, recovered=bool(r_), prepared=None if p_ is None else bool(p_))
                                for n, r_, p_ in db.execute("SELECT name, recovered, prepared FROM outcomes ORDER BY recorded")],
                      halts=[r_ for r_, in db.execute("SELECT reason FROM halts ORDER BY recorded")])
    save(out/"observations.json", observations)
    save(out/"manifest.json", dict(
        topology="infrastructure-wlan-to-ethernet-peer", capture_scope="peer-side Ethernet only",
        limit="images predate the #070 Hosted RPC lifetime correction", cases=cases, ledger=ledger,
        ledger_076_sha256=local.sha((root/LEDGER).read_bytes()),
        closed_ledgers={f.stem: local.sha(f.read_bytes()) for f in closed},
        observations_sha256=local.sha((out/"observations.json").read_bytes())))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("root", type=Path)
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    s = sub.add_parser("prepare")
    s.add_argument("previous", type=Path)
    sub.add_parser("check")
    for name in ("run", "analyze"):
        s = sub.add_parser(name)
        s.add_argument("case", choices=ORDER)
    s = sub.add_parser("publish")
    s.add_argument("output", type=Path)
    s.add_argument("closed", type=Path, nargs="+")
    args = ap.parse_args()
    root = local.private_root(args.root)
    if args.action == "init":
        init(root)
    elif args.action == "prepare":
        prepare(root, args.previous)
        print("PASS #076 inventory equals #074 and the live adapter; hotspot adapter down")
    elif args.action == "check":
        ic.endpoint(read(root/"ethernet/app.json"))
        for case in ORDER:
            images(root, case)
        print("PASS endpoint and all three images")
    elif args.action == "analyze":
        a = analyze(root, args.case)
        print(json.dumps(dict(verdict=a["verdict"], device=a["device"], traffic=a["traffic"],
                              prepared=a["prepared"], recovery=a["recovery"]), indent=2))
    elif args.action == "publish":
        args.output.mkdir(exist_ok=True)
        publish(root, args.output, args.closed)
    else:
        import msvcrt
        with (root/"runner.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            reason = run(root, args.case)
            print("case concluded", args.case, "HALT: "+reason if reason else "continue")
