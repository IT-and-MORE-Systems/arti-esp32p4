"""#174 (LAB ONLY): the first onion opens of the long run, and what ran beside them.

  python -B opens174.py PRIVATE [--starts]

The lab opens an onion connection of its own right after READY, before the messenger's core does. That early open is the true first
open after a start and is reported first; the core's own first open shares its descriptor and circuit and is reported apart.
Opens belong to their START here (from `tor_start` to the next `tor_stopping`), not to the runner's case: a row can come after the
case has ended. Counts, times and phase names only: no host, no address, no relay label."""
import json
import re
import statistics
import sys
from pathlib import Path

import sum174 as s

FAILED_GUARD = re.compile(r"Could not connect to guard")
TLS = re.compile(r"E \((\d+)\) SMP_TLS: TLS handshake failed: wolfSSL error (-?\d+)")


def starts(root):
    """Every start of the run: its case, its rows up to the next stop, its opens."""
    metas = [json.loads(x) for x in (root / "cases.jsonl").read_text().splitlines() if x.strip()]
    logs = {}
    for m in metas:
        if m["kind"] not in ("cold", "warm", "cycle"):
            continue
        if m["run"] not in logs:
            logs[m["run"]] = (root / "runs" / m["run"] / "device.uart").read_bytes().decode("latin1")
        text = logs[m["run"]]
        a, b = m["log"]
        piece = text[a:b]
        at = [x.start() for x in re.finditer(r'"event":"tor_start"', piece)]
        stop = [x.start() for x in re.finditer(r'"event":"tor_stopped"', piece)]
        begin = a + (next(p for p in at if p > stop[0]) if m["kind"] == "cycle" else at[0])
        end = text.find('"event":"tor_stopping"', begin)
        line = text.rfind("\n", 0, begin) + 1
        # A little more than the stop: an open it cuts off prints its row then.
        yield m, s.Case(text[line:(end if end > 0 else len(text)) + 400])


def beside(c, a, b, load):
    """What ran on the board between the board times a and b (ms)."""
    out = []
    cpu = [r for r in c.get("cpu") if a <= r["ms"] <= b + 2200]
    if cpu:
        tot = [sum(r[k] for k in ("rt", "dec", "tor", "load", "idle", "other", "sampler")) or 1 for r in cpu]
        share = lambda *ks: round(100 * sum(sum(r[k] for k in ks) / t for r, t in zip(cpu, tot)) / len(cpu))
        out.append(f"CPU: Tor {share('rt', 'dec', 'tor')} %, display load {share('load')} %, idle {share('idle')} %")
    elif load:
        out.append("display load (no CPU row)")
    saves, updates = s.windows(c)
    if any(x < b and y > a for x, y in saves):
        out.append("a save")
    if any(x < b and y > a for x, y in updates) or any(r.get("kind") == 0 and a <= r.get("ms", 0) <= b for r in c.get("dir_body")):
        out.append("a refresh")
    n = sum(1 for r in c.get("dir_body") if r.get("kind") == 2 and a <= r.get("ms", 0) <= b)
    if n:
        out.append(f"{n} microdescriptor rows")
    return out


def look(m, c):
    rd = s.ready_facts(c, 0)
    ready = rd["ready_at"]
    opens = [(p, r) for p, r in c.by.get("stream_open", []) if r.get("onion") and r.get("purpose") == 0]
    iso = opens[0][1]["iso"] if opens else None
    opens = sorted(((r["at"] - r["ms"], p, r) for p, r in opens if r["iso"] == iso), key=lambda x: x[0])
    out = {"n": m["n"], "kind": "cold" if m["kind"] == "cold" else "stored", "load": bool(m.get("load")), "ready_s": rd["ready_s"]}
    warm = c.first("warmup")
    out["warmup_row"] = [(t["rc"], t["ms"]) for t in warm["tries"]] if warm else None
    ph = [(x["phase"], x["ms"]) for _, x in c.phases() if ready is None or x["ms"] >= ready]
    # `dir_update` shows only while the relay is online (else the phase stays `relay_connect`), so either phase is the first proof.
    online = next((ms for n, ms in ph if n in ("ready", "dir_update")), None)
    out["online_s"] = round((online - ready) / 1000, 1) if online and ready else None
    # Before the stop only: a stop ends a running handshake too. The log's clock runs up to 2.2 s ahead of the board time.
    until = (c.pos("tor_stopping") or [len(c.text)])[0]
    out["tls_failed_s"] = [round((int(x[1]) - 1700 - ready) / 1000) for x in TLS.finditer(c.text[:until]) if ready and int(x[1]) - 1700 > ready] if ready else []
    ends = [r["ms"] for r in c.get("cpu") + c.get("eta") if ready and r["ms"] > ready]
    out["session_s"] = round((max(ends) - ready) / 1000) if ends else None
    refresh = [r["ms"] for r in c.get("dir_body") if r.get("kind") == 0 and ready and r["ms"] > ready]
    out["refresh_before_online_s"] = round((refresh[0] - ready) / 1000) if refresh and (online is None or refresh[0] < online) else None
    bodies = [r["ms"] for r in c.get("dir_body") if r.get("kind") == 3]
    for i, who in enumerate(("lab", "core")):
        if i >= len(opens):
            out[who] = None
            continue
        a, p, r = opens[i]
        b = r["at"]
        d = [x for x in bodies if a <= x <= b]
        out[who] = {"rc": s.RC.get(r["rc"], r["rc"]), "s": round(r["ms"] / 1000, 1), "after_ready_s": round((a - ready) / 1000, 1) if ready else None,
                    "to_descriptor_s": round((d[-1] - a) / 1000, 1) if d else None, "rest_s": round((b - d[-1]) / 1000, 1) if d else None, "descriptors": len(d),
                    "beside": beside(c, a, b, out["load"]),
                    "guard_failed": sum(1 for x in FAILED_GUARD.finditer(c.text[max(0, (c.pos("tor_ready") or [0])[0]):p]))}
    return out


def line(v):
    v = sorted(v)
    if not v:
        return "-"
    p90 = v[min(len(v) - 1, int(0.9 * len(v)))]
    return f"n {len(v)}, median {statistics.median(v):.1f}, 90 % within {p90:.1f}, slowest {v[-1]:.1f}"


def main():
    all_ = [look(m, c) for m, c in starts(Path(sys.argv[1]))]
    for who, name in (("lab", "EARLY OPEN (lab, the true first open)"), ("core", "THE CORE'S OWN FIRST OPEN")):
        print("==", name)
        for load in (False, True):
            for kind in ("cold", "stored"):
                g = [x for x in all_ if x["load"] == load and x["kind"] == kind]
                has = [x for x in g if x[who]]
                ok = [x for x in has if x[who]["rc"] == "ok"]
                cut = [x for x in has if x[who]["rc"] == "CANCELLED"]
                bad = [x for x in has if x[who]["rc"] not in ("ok", "CANCELLED")]
                print(f"{kind:6} load {int(load)}: starts {len(g)}, no row {[x['n'] for x in g if not x[who]]}, cut by the stop {[(x['n'], x[who]['s']) for x in cut]}, FAILED {[(x['n'], x[who]) for x in bad]}")
                print(f"        seconds: {line([x[who]['s'] for x in ok])}; begins after READY: {line([x[who]['after_ready_s'] for x in ok if x[who]['after_ready_s'] is not None])}")
                d = [x for x in ok if x[who]["to_descriptor_s"] is not None]
                print(f"        to the descriptor: {line([x[who]['to_descriptor_s'] for x in d])}; introduction and rendezvous: {line([x[who]['rest_s'] for x in d])}")
                med = statistics.median([x[who]["s"] for x in ok])
                for x in sorted(ok, key=lambda x: -x[who]["s"]):
                    slow = x[who]["s"] > 2 * med
                    if slow or x in sorted(ok, key=lambda x: -x[who]["s"])[:3]:
                        print(f"        {'SLOW' if slow else 'top '} case {x['n']}: {x[who]}")
    print("== RELAY ONLINE after READY (open, TLS and login; with every new try)")
    for load in (False, True):
        for kind in ("cold", "stored"):
            g = [x for x in all_ if x["load"] == load and x["kind"] == kind]
            for with_, part in (("no refresh before it", [x for x in g if x["refresh_before_online_s"] is None]), ("a refresh before it", [x for x in g if x["refresh_before_online_s"] is not None])):
                if part:
                    print(f"{kind:6} load {int(load)}, {with_}: {line([x['online_s'] for x in part if x['online_s'] is not None])}; stopped before it was online {[(x['n'], x['session_s']) for x in part if x['online_s'] is None]}")
                    if part[0]["refresh_before_online_s"] is not None:
                        print("        ", [(x["n"], "refresh from", x["refresh_before_online_s"], "online", x["online_s"], "handshake failed at", x["tls_failed_s"]) for x in part])
                    else:
                        print("         handshake failed:", [(x["n"], x["tls_failed_s"], "session", x["session_s"]) for x in part if x["tls_failed_s"]])
    # Cross-check: the lab's own row says the same as the stream's row.
    off = [(x["n"], x["warmup_row"], x["lab"]) for x in all_ if x["warmup_row"] and x["lab"] and abs(x["warmup_row"][0][1] / 1000 - x["lab"]["s"]) > 0.3]
    print("lab row and stream row differ:", off, "| lab rows with a second try:", [(x["n"], x["warmup_row"]) for x in all_ if x["warmup_row"] and len(x["warmup_row"]) > 1])
    if "--starts" in sys.argv:
        for x in all_:
            print(json.dumps(x))


if __name__ == "__main__":
    main()
