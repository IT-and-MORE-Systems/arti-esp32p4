"""Replay the private #072 transcripts through the current interpreter.

Each transcript must still match its digest in review-072/manifest.json. The
replayed telemetry verdicts are compared with the stored #072 analysis, and the
current progression rule is reapplied to ps-min. Only digests and verdicts are
written.
"""
import argparse
from pathlib import Path

import ps_campaign as pc
from ps_campaign import local, read, save
from ps_telemetry import interpret

FIELDS = ("image", "setup", "attempted", "exchange", "retirement", "restoration", "terminal")


def replay(root, out):
    published = read(pc.HERE/"review-072/manifest.json")["cases"]
    rows = {}
    for case in pc.EXPECTED:
        folder = root/"hotspot"/case
        raw = (folder/"device.uart").read_bytes()
        stored = read(folder/"analysis.json")
        if (local.sha(raw) != published[case]["evidence"]["device.uart"]
                or local.sha((folder/"analysis.json").read_bytes()) != published[case]["evidence"]["analysis.json"]):
            raise ValueError("transcript or analysis differs from review-072")
        now = interpret(raw, case, published[case]["elf"])
        before = {k: stored["verdicts"][k] for k in FIELDS}
        after = {k: now[k] for k in FIELDS}
        rows[case] = dict(uart_sha256=local.sha(raw), verdicts_072=before, verdicts_replayed=after,
                          unchanged=before == after and stored["telemetry"]["issues"] == now["issues"],
                          issues=now["issues"], device=now["device"],
                          progression=pc.proceed(dict(verdicts=dict(stored["verdicts"], terminal=now["terminal"]),
                                                      telemetry=now)) if case == "ps-min" else None)
    save(out, rows)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    for case, row in replay(local.private_root(a.root), a.output).items():
        print(case, "unchanged" if row["unchanged"] else "CHANGED", row["verdicts_replayed"], row["device"],
              row["progression"])
