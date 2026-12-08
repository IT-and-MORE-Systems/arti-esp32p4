"""#078 COM8 runner: Hosted receive-stall images, the C6 updater and the
acceptance runs over the infrastructure WLAN path of #074 and #076.

Same Ethernet adapter and endpoint checks, the same peer-side Ethernet recorder
(capture filter: the board's station MAC), the same controlled fixture
(channel_fixture.Peer) and RAM-only provisioning as #076. Differences:

* One simple connection count (connections.json), at most 20 local TCP
  connections. Each run reserves its legs (2) directly before the provisioning
  frame. Retries are allowed. No per-case ledger.
* No #049 recovery between runs. board.py install checks the installed image,
  table and the complete Guard partition (read only) before every write.
  `finish` restores #049 once and verifies it.
* Images are staged from the #078 lab build directories with their digests.

The capture is PEER-SIDE ONLY. No whole-device or no-leak claim.
"""
import argparse
from contextlib import ExitStack
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rxdiag"))
sys.path.insert(0, str(HERE.parent))
import infra_campaign as ic  # noqa: E402
import infra_cases as cases  # noqa: E402
import ps_campaign as pc  # noqa: E402
from ps_campaign import local, provision, read, save  # noqa: E402

LIMIT = 20
LEGS = {"channel-loss": 2, "held": 2, "linger": 2}
SOURCES = (*cases.SOURCES, "hosted78/runner.py", "hosted78/generate.py", "hosted78/h78_emit.c", "hosted78/h78.h")
MEMBERS = ("arti_runtime_probe.bin", "arti_runtime_probe.elf", "sdkconfig", "flasher_args.json",
           "bootloader/bootloader.bin", "partition_table/partition-table.bin")
H78 = re.compile(rb'SG27 \{"event":"(h78_[a-z_]{2,16}|u_[a-z_]{2,24})","value":-?[0-9]{1,12}\}')
UPDATER_BOOT = re.compile(rb'SG27 \{"event":"boot","experiment":"078u","elf_sha256":"([0-9a-f]{64})"\}')


# ---------------------------------------------------------------- bookkeeping

def connections(root):
    path = root / "connections.json"
    return read(path) if path.is_file() else dict(limit=LIMIT, reserved=0, runs=[])


def reserve(root, label, case):
    """Charge the run's TCP legs before the provisioning frame. Fails closed at 20."""
    book = connections(root)
    legs = LEGS[case]
    if book["reserved"] + legs > LIMIT:
        raise ValueError("connection budget exhausted")
    if any(r["label"] == label for r in book["runs"]):
        raise ValueError("run label already charged")
    book["reserved"] += legs
    book["runs"].append(dict(label=label, case=case, legs=legs, at=time.time()))
    tmp = root / "connections.tmp"
    tmp.write_text(json.dumps(book, indent=1), encoding="ascii")
    os.replace(tmp, root / "connections.json")
    return book["reserved"]


def installed(root):
    path = root / "installed.json"
    return read(path)["matched"] if path.is_file() else None


def set_installed(root, matched):
    save(root / "installed.json", dict(matched=str(matched) if matched else None))


def stage(root, label, build, *, image=None):
    """Copy one build directory's flash members into root/matched/LABEL and check its layout."""
    from board import layout
    matched = root / "matched" / label
    if matched.exists():
        raise ValueError("label already staged")
    for name in MEMBERS:
        src = Path(build) / name
        if name == "sdkconfig":
            src = Path(image)
        dest = matched / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    layout(matched)
    ids = {name: local.sha((matched / name).read_bytes()) for name in MEMBERS}
    save(matched / "identity.json", ids)
    return ids


def install(root, cfg, matched):
    current = installed(root)
    options = ["--candidate", str(matched)] + (["--current", current] if current else [])
    try:
        local.board_step(root, cfg, "install", *options)
    except ValueError:
        # The installer may have written before losing acknowledgement.
        try:
            local.board_step(root, cfg, "verify", "--current", str(matched))
        except ValueError:
            raise ValueError("COM8 install failed; installed image unknown") from None
    set_installed(root, matched)


# ---------------------------------------------------------------- runs

def receiver(receipt, loss):
    base = cases.receiver(receipt, loss)
    def receive(raw):
        if H78.fullmatch(raw):
            return raw.decode("ascii")
        return base(raw)
    return receive


def run(root, label, case):
    from channel_fixture import Peer, tls_material
    from hotspot_station import station_checker
    e = root / "ethernet"
    cfg = read(e / "app.json")
    if cfg["capture_mode"] != "ethernet-peer" or cfg["board"] is not None:
        raise ValueError("unexpected endpoint policy")
    host = ic.endpoint(cfg)
    credentials = Path(cfg["credentials"])
    if local.sha(credentials.read_bytes()) != cfg["credentials_sha256"]:
        raise ValueError("WLAN credential file changed")
    if connections(root)["reserved"] + LEGS[case] > LIMIT:
        raise ValueError("connection budget exhausted")
    matched = root / "matched" / label.split("-run")[0]
    ids = read(matched / "identity.json")
    host_rev, hashes = pc.sources(SOURCES)
    folder = root / "runs" / label
    folder.mkdir(parents=True)
    receipt = dict(label=label, case=case, terminal_basis=None)
    loss = threading.Event()
    with tempfile.TemporaryDirectory(dir=folder) as work:
        path = Path(work)
        tls_material(path)
        peer = Peer(path, case, bind=str(host), board=None, duration=465, station_check=station_checker(cfg),
                    station_lost=cases.release_condition(loss) if case == "channel-loss" else None)
        port = int.from_bytes(peer.record[4:6], "big")
        manifest = dict(assignment="078", label=label, case=case, legs=LEGS[case],
                        topology="infrastructure-wlan-to-ethernet-peer",
                        capture_scope="peer-side Ethernet, frames to or from the board station MAC",
                        fixture="controlled-tor-link-058", image=ids, image_label=matched.name,
                        release_condition=("device station_loss_observed or real EOF; independent departure UNAVAILABLE"
                                           if case == "channel-loss" else None),
                        host_revision=host_rev, sources=hashes, endpoint=str(host), port=port,
                        inventory_sha256=local.sha(local.encoded(cfg)))
        save(folder / "manifest.json", manifest)
        receipt["manifest_sha256"] = local.sha(local.encoded(manifest))
        cap = ic.EthernetCapture(cfg["interface_guid"], folder, cfg["station_mac"])
        def frame(_):
            ic.endpoint(cfg)
            if (not cap.alive() or not peer.worker.is_alive() or read(folder / "manifest.json") != manifest
                    or read(e / "app.json") != cfg):
                raise ValueError("capture, peer or manifest changed")
            return provision.uart_frame(credentials, peer.record, provision.CASES.get(case, 0))
        try:
            with cap:
                install(root, cfg, matched)
                if not cap.alive() or not peer.worker.is_alive():
                    raise ValueError("readiness lost before diagnostic boot")
                receipt["boot"] = cap.stamp("boot")
                until = time.monotonic() + 252
                try:
                    args = SimpleNamespace(elf=matched / "arti_runtime_probe.elf", case=case, output=folder / "device.uart")
                    receipt["provision_rc"] = provision.run(
                        args, frame_builder=frame, before_write=lambda _: receipt.__setitem__(
                            "reserved_total", reserve(root, label, case)),
                        deadline_seconds=252, receive_filter=receiver(receipt, loss))
                finally:
                    if receipt["terminal_basis"] is None:
                        time.sleep(max(0, until - time.monotonic()))
                    receipt["terminal"] = cap.stamp("terminal")
                    time.sleep(5)
                    receipt["stopped"] = cap.stamp("tail")
        finally:
            try:
                peer.finish()
            except ValueError as exc:
                receipt["peer_error"] = str(exc)
            save(folder / "peer.json", dict(events=peer.events, errors=peer.errors, timings=peer.timings,
                                            addresses=peer.station_addresses))
            receipt.update(peer=peer.events, capture_ready=getattr(cap, "ready_at", None),
                           continuous=cap.continuous, drops=cap.drops,
                           recorder_clocks=getattr(cap, "clocks", {}), capture_filter="ether host <station>")
            for name, key in (("device.uart", "uart_sha256"), ("ethernet.pcapng", "capture_sha256"),
                              ("peer.json", "peer_sha256")):
                if (folder / name).is_file():
                    receipt[key] = local.sha((folder / name).read_bytes())
            save(folder / "receipt.json", receipt)
    return analyze(root, label)


def update(root, label, seconds=420):
    """Install the C6 updater and record its UART until the second boot reports
    the C6 version, the updater stops, or the window ends. No TCP connection."""
    import serial
    from esptool.reset import HardReset
    cfg = read(root / "ethernet/app.json")
    matched = root / "matched" / label.split("-run")[0]
    elf = local.sha((matched / "arti_runtime_probe.elf").read_bytes())
    folder = root / "runs" / label
    folder.mkdir(parents=True)
    install(root, cfg, matched)
    boots, results, lines = 0, 0, []
    port = serial.Serial(port=None, baudrate=115200, timeout=.25)
    port.dtr = port.rts = False
    port.port = "COM8"
    with port, (folder / "device.uart").open("x", encoding="ascii") as out:
        port.reset_input_buffer()
        HardReset(port)()
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            raw = port.read_until(b"\n", 2048).strip()
            boot = UPDATER_BOOT.fullmatch(raw)
            if boot:
                if boot[1].decode() != elf:
                    raise ValueError("unexpected updater identity")
                boots += 1
            elif not H78.fullmatch(raw) and not raw.startswith(b'SG27 {"event":"result"'):
                continue
            line = raw.decode("ascii")
            lines.append(line)
            print(line, file=out, flush=True)
            if line.startswith('SG27 {"event":"result"'):
                results += 1
                break
    events = cases.device_events("\n".join(lines).encode())
    summary = dict(label=label, boots=boots, events=events, elf=elf,
                   attempts=[v for k, v in events if k == "u_attempt"])
    save(folder / "update.json", summary)
    return summary


def finish(root):
    cfg = read(root / "ethernet/app.json")
    current = installed(root)
    if current:
        local.board_step(root, cfg, "recover", "--current", current)
    set_installed(root, None)
    local.board_step(root, cfg, "verify")
    result = local.recovery_boot()
    save(root / "recovery.json", result)
    return result


# ---------------------------------------------------------------- analysis

def h78(events):
    """Counter snapshots by stage."""
    out, cur = {}, None
    for k, v in events:
        if k == "h78_stage":
            cur = out.setdefault(str(v), {})
        elif k.startswith("h78_") and k[4:] in ("fixed", "tlv_seen", "cp_mode", "tx_q", "sw_aggr", "target"):
            out.setdefault("init", {})[k[4:]] = v
        elif k.startswith("h78_") and cur is not None:
            cur[k[4:]] = v
    return out


def analyze(root, label):
    from channel_fixture import complete_events
    from results import packets
    p = root / "runs" / label
    cfg = read(root / "ethernet/app.json")
    m, r, peer = (read(p / n) for n in ("manifest.json", "receipt.json", "peer.json"))
    for name, key in (("device.uart", "uart_sha256"), ("ethernet.pcapng", "capture_sha256"), ("peer.json", "peer_sha256")):
        if local.sha((p / name).read_bytes()) != r[key]:
            raise ValueError("receipt mismatch")
    case = m["case"]
    events = cases.device_events((p / "device.uart").read_bytes())
    terminal = cases.first(events, "result")
    terminal = tuple(terminal) if terminal is not None and r["terminal_basis"] == "device-result" else None
    peer_ok = not peer["errors"] and complete_events(case, peer["events"])
    timeline, bound = packets(p / "ethernet.pcapng", dict(cfg, port=m["port"]))
    lan = ipaddress.IPv4Network(cfg["approved_lan"])
    streams = sorted({x["stream"] for x in timeline})
    flows = []
    for s in streams:
        flow = [x for x in timeline if x["stream"] == s]
        flows.append(dict(
            stream_index=streams.index(s),
            board_syns=sum(1 for x in flow if x["sender"] == "board" and x["flags"] & 0x12 == 0x02),
            board_fin=any(x["sender"] == "board" and x["flags"] & 0x01 for x in flow),
            board_rst=any(x["sender"] == "board" and x["flags"] & 0x04 for x in flow),
            peer_fin=any(x["sender"] == "peer" and x["flags"] & 0x01 for x in flow),
            last_board_ms=max((x["ms"] for x in flow if x["sender"] == "board"), default=None),
            last_peer_ms=max((x["ms"] for x in flow if x["sender"] == "peer"), default=None)))
    metrics = (cases.channel_metrics(events, peer["events"]) if case == "channel-loss"
               else cases.stress_metrics(case, events))
    if case == "channel-loss":
        legs = metrics["legs"]
        ok = (terminal == ("PASS", 0) and len(legs) == 2 and all(l["authenticated_us"] is not None for l in legs)
              and metrics["loss"]["station_loss_observed"] == 1 and metrics["loss"]["station_reconnected"] == 1
              and legs[-1]["owned_workers"] == 0 and peer_ok)
    elif case == "linger" and cases.first(events, "stress_wait_enter") is None:
        ok = None
    else:
        ok = terminal == ("PASS", 0) and peer_ok and metrics.get("owned_workers") == 0
    result = dict(
        label=label, case=case, image=m["image_label"],
        verdict="INCONCLUSIVE" if terminal is None else ("NOT_STIMULATED" if ok is None else ("PASS" if ok else "FAIL")),
        device=dict(terminal=terminal), h78=h78(events),
        peer=dict(events=peer["events"], errors=peer["errors"], complete=peer_ok,
                  sources_in_ethernet_subnet=all(ipaddress.IPv4Address(a) in lan for a in peer["addresses"])),
        traffic=dict(reserved=m["legs"], board_openings=pc.openings(timeline),
                     peer_accepts=peer["events"].count("accept")),
        flows=flows, metrics=metrics,
        capture=dict(scope="PEER-SIDE ONLY", interface_bound=bound, continuous=r["continuous"], drops=r["drops"],
                     whole_device_coverage="NOT CLAIMED"),
        path=dict(association="UNVERIFIED", serving_ap_band_bssid="UNVERIFIED"))
    save(p / "analysis.json", result)
    save(p / "packets.json", timeline)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("prepare"); s.add_argument("previous", type=Path)
    s = sub.add_parser("backup")
    s = sub.add_parser("stage"); s.add_argument("label"); s.add_argument("build"); s.add_argument("sdkconfig")
    s = sub.add_parser("run"); s.add_argument("label"); s.add_argument("case", choices=sorted(LEGS))
    s = sub.add_parser("update"); s.add_argument("label")
    s = sub.add_parser("analyze"); s.add_argument("label")
    s = sub.add_parser("finish")
    a = parser.parse_args()
    root = a.root
    if a.cmd == "prepare":
        root.mkdir(exist_ok=True)
        print(json.dumps(sorted(cases.prepare(root, a.previous))))
    elif a.cmd == "backup":
        local.board_step(root, read(root / "ethernet/app.json"), "backup")
        print("PASS backup: #049 installed, table and 262144 Guard bytes verified")
    elif a.cmd == "stage":
        print(json.dumps(stage(root, a.label, a.build, image=a.sdkconfig), indent=1))
    elif a.cmd == "run":
        r = run(root, a.label, a.case)
        print(json.dumps(dict(verdict=r["verdict"], terminal=r["device"]["terminal"], h78=r["h78"],
                              openings=r["traffic"]["board_openings"], reserved=connections(root)["reserved"]),
                         indent=1))
    elif a.cmd == "update":
        print(json.dumps(update(root, a.label), indent=1))
    elif a.cmd == "analyze":
        print(json.dumps(analyze(root, a.label)["verdict"]))
    elif a.cmd == "finish":
        print(json.dumps(finish(root)))


if __name__ == "__main__":
    main()
