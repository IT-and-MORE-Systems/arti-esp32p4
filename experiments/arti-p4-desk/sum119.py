"""#119 (LAB ONLY): one start's numbers from a private capture, the same way for
every run of the cold start A/B (r117a against r119a) and for the earlier runs
(t117c, t118c): phase times, time after `torgo`, the microdescriptor phase
(`dir_microdescs` to `first_circuit`), and the CPU shares (per mille of both
cores, weighted by each SG115 cpu row's window) of Tor's runtime (`rt`), the
display load (`load`), idle and the rest, over that phase and over the whole
start (`torgo` to `ready`). Also the compact file rows, task-watchdog reports
and the lowest internal RAM. Counts and times only; the capture stays private.

  python -B sum119.py PRIVATE/runs/RUN [RUN ...]
"""
import json
import sys
from pathlib import Path

SHARES = ("rt", "dec", "tor", "load", "idle", "other", "sampler")


def keep_first(pairs):
    d = {}
    for k, v in pairs:
        d[k if k not in d else k + "_on"] = v
    return d


def rows(path):
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        i = line.find("{")
        if i < 0 or not line.startswith("SG"):
            continue
        try:
            yield line[:i].strip(), json.loads(line[i:], object_pairs_hook=keep_first)
        except ValueError:
            continue


def shares(cpu, a, b):
    sel = [r for r in cpu if a is not None and b is not None and a <= r["ms"] <= b]
    w = sum(r.get("window_ms", 0) for r in sel)
    if not w:
        return None
    out = {k: round(sum(r.get(k, 0) * r.get("window_ms", 0) for r in sel) / w) for k in SHARES}
    out["rows"] = len(sel)
    out["fps10"] = round(sum(r.get("fps10", 0) * r.get("window_ms", 0) for r in sel) / w)
    out["wnd0"] = f"{sum(1 for r in sel if r.get('tcp_n', 0) and r.get('wnd_min', 1) == 0)}/{len(sel)}"
    return out


def one(folder):
    phases, cpu, out = {}, [], {"run": folder.name}
    torgo = None
    wdt = 0
    internal = []
    for tag, r in rows(folder / "device.uart"):
        ev = r.get("event")
        if tag.startswith("SG96") and ev == "phase":
            if r.get("phase") == "net_link":   # a new boot: only the last one counts
                phases, cpu, torgo, internal = {}, [], None, []
            phases.setdefault(r["phase"], r["ms"])
        elif ev == "cpu" and "window_ms" in r:
            cpu.append(r)
        elif ev == "torgo":
            torgo = r.get("ms")
        elif ev in ("dir_loaded", "tor_ready", "dir_saved", "dir_compact_saved", "guards_loaded"):
            keep = {"dir_loaded": lambda x: (x.get("loaded") or {}).get("compact"),
                    "tor_ready": lambda x: x.get("compact_load"),
                    "dir_saved": lambda x: x.get("compact"),
                    "dir_compact_saved": lambda x: x.get("compact"),
                    "guards_loaded": lambda x: {"compact_key": x.get("compact_key"),
                                                "compact_key_error": x.get("compact_key_error")}}[ev](r)
            out.setdefault("compact", []).append({ev: keep})
        if isinstance(r.get("res"), dict) and isinstance(r["res"].get("internal"), list):
            internal.append(r["res"]["internal"][1])
        if isinstance(r.get("internal"), list) and tag.startswith("SG") and ev in ("mem", "mem2"):
            internal.append(r["internal"][1])
    text = (folder / "device.uart").read_text(encoding="utf-8", errors="replace")
    wdt = text.count("Task watchdog got triggered")
    start = torgo if torgo is not None else phases.get("clock")
    md, fc, rd = phases.get("dir_microdescs"), phases.get("first_circuit"), phases.get("ready")
    out.update({
        "torgo_ms": torgo, "phases_ms": phases,
        "ready_after_torgo_ms": rd - start if rd and start is not None else None,
        "first_circuit_after_torgo_ms": fc - start if fc and start is not None else None,
        "consensus_phase_ms": (phases.get("dir_certs") or 0) - (phases.get("dir_consensus") or 0) if phases.get("dir_certs") else None,
        "microdescs_phase_ms": fc - md if fc and md else None,
        "cpu_microdescs_permille": shares(cpu, md, fc),
        "cpu_start_permille": shares(cpu, start, rd),
        "task_wdt_reports": wdt,
    })
    return out


def main():
    print(json.dumps([one(Path(p)) for p in sys.argv[1:]], indent=1))


if __name__ == "__main__":
    main()
