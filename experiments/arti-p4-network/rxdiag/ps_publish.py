"""Reduce the private #072 cases to public hashes and role-only observations.

Only digests of private files are published. Observations keep verdicts,
controller values, SG64 rows, relative role-only packet timelines, capture
counters and recovery results. No address, station identity, credential or
raw capture leaves the private root.
"""
import argparse
from pathlib import Path

import ps_campaign as pc
from ps_campaign import local, observe, read, save

CAPTURE = ("arp","decode_errors","dhcp_release","dhcp_rx","dhcp_tx","drops","duration_s","encrypted",
           "filtered","flows_complete","format","frames","link_types","mapped","sessions","snaplen","truncated")


def publish(root, out, closed):
    cases, observations = {}, {}
    for case in pc.EXPECTED:
        folder = root/"hotspot"/case
        if not folder.is_dir():
            continue
        manifest, receipt = read(folder/"manifest.json"), read(folder/"receipt.json")
        analysis = read(folder/"analysis.json") if (folder/"analysis.json").is_file() else None
        cases[case] = dict(application=manifest["artifacts"]["arti_runtime_probe.bin"],
                           elf=manifest["artifacts"]["arti_runtime_probe.elf"],
                           requested_mode=manifest["requested_mode"],
                           evidence={p.name: local.sha(p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file()})
        raw = (folder/"device.uart").read_bytes() if (folder/"device.uart").is_file() else b""
        clocks = receipt.get("recorder_clocks", {})
        row = dict(stages=[[int(v) for v in hit.groups()] for line in raw.splitlines()
                           if (hit := observe.ROW.fullmatch(line))],
                   provision_rc=receipt.get("provision_rc"), terminal_basis=receipt.get("terminal_basis"),
                   peer_events=receipt.get("peer"),
                   boot_to_tail_s=(clocks["tail"][1]-clocks["boot"][1]) if {"boot","tail"} <= set(clocks) else None)
        if analysis:
            t = analysis["telemetry"]
            row.update(verdicts=analysis["verdicts"], controller=t["evidence"], device=t["device"],
                       expected_controller_rc=t["expected_controller_rc"], telemetry_issues=t["issues"],
                       observation=t["sg64"], dimensions=analysis["dimensions"], packets=analysis["packets"],
                       capture={k: analysis["stats"][k] for k in CAPTURE if k in analysis["stats"]},
                       peer_result=analysis["peer_result"], recovery=analysis["recovery"],
                       tail_s=analysis["tail_seconds"])
        observations[case] = row
    save(out/"observations.json", observations)
    manifest = dict(archive=pc.ARCHIVE, generator_revision=pc.GENERATOR, rust_archive=pc.RUST,
                    cases=cases, ledger_072_sha256=local.sha((root/pc.LEDGER).read_bytes()),
                    closed_ledgers={p.stem: local.sha(p.read_bytes()) for p in closed},
                    observations_sha256=local.sha((out/"observations.json").read_bytes()),
                    stage_columns=["slot","stage","elapsed_us","a","b"])
    hosts = {read(root/"hotspot"/c/"manifest.json")["host_revision"] for c in cases}
    manifest["host_revision"] = sorted(hosts)
    manifest["host_sources"] = {c: read(root/"hotspot"/c/"manifest.json")["sources"] for c in cases}
    save(out/"manifest.json", manifest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("closed", type=Path, nargs="+")
    a = p.parse_args()
    a.output.mkdir(exist_ok=True)
    publish(local.private_root(a.root), a.output, a.closed)
