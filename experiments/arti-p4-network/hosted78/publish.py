"""#078: publish role-only observations and digests of every #078 run.

Usage: python -B publish.py PRIVATE_ROOT OUT_DIR

Reads the private run folders written by runner.py and writes
OUT_DIR/observations.json and OUT_DIR/manifest.json. Published: verdicts,
device terminals, Hosted counters by stage, channel and stress metrics,
per-stream TCP flags and times, peer event names, updater events, image
digests, evidence digests and the connection count. Not published: addresses,
ports, MACs, the endpoint, the inventory, raw UART, captures, peer records and
keys. local_privacy.py scans the staged result as before.
"""
import json
from hashlib import sha256
from pathlib import Path
import sys

STREAM_KEYS = ("stream_index", "board_syns", "board_fin", "board_rst", "peer_fin", "last_board_ms", "last_peer_ms")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def error_kind(text):
    """Exception class name only; messages can carry addresses."""
    head = str(text).split(":", 1)[0].strip()
    return head if head.replace("_", "").isalnum() else "error"


def observation(folder):
    if (folder / "update.json").is_file():
        u = load(folder / "update.json")
        return dict(kind="c6-update", boots=u["boots"], attempts=u["attempts"],
                    events=[[k, v] for k, v in u["events"]])
    a = load(folder / "analysis.json")
    peer = a["peer"]
    return dict(
        kind="channel" if a["case"] == "channel-loss" else "stress", case=a["case"], image=a["image"],
        verdict=a["verdict"], device=a["device"], hosted=a["h78"],
        peer=dict(events=peer["events"], errors=[error_kind(e) for e in peer["errors"]], complete=peer["complete"],
                  sources_in_ethernet_subnet=peer["sources_in_ethernet_subnet"]),
        traffic=a["traffic"], streams=[{k: f[k] for k in STREAM_KEYS} for f in a["flows"]],
        metrics=a["metrics"], capture=a["capture"], path=a["path"])


def main(root, out):
    runs = sorted(p for p in (root / "runs").iterdir() if p.is_dir())
    observations = {p.name: observation(p) for p in runs}
    book = load(root / "connections.json")
    images = {p.name: load(p / "identity.json") for p in sorted((root / "matched").iterdir()) if p.is_dir()}
    evidence, revisions = {}, {}
    for p in runs:
        evidence[p.name] = {f.name: digest(f) for f in sorted(p.iterdir()) if f.is_file()}
        if (p / "manifest.json").is_file():
            revisions[p.name] = load(p / "manifest.json")["host_revision"]
    manifest = dict(
        assignment="078", capture_scope="peer-side Ethernet only", whole_device_coverage="NOT CLAIMED",
        connections=dict(limit=book["limit"], reserved=book["reserved"],
                         runs=[dict(label=r["label"], case=r["case"], legs=r["legs"]) for r in book["runs"]]),
        images=images, host_revisions=revisions, evidence=evidence,
        recovery=load(root / "recovery.json") if (root / "recovery.json").is_file() else None)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in (("observations.json", observations), ("manifest.json", manifest)):
        (out / name).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="ascii")
    print(json.dumps({k: v.get("verdict", v["kind"]) for k, v in observations.items()}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
