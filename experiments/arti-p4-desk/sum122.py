"""#122 (LAB ONLY): one run's numbers per boot from a private capture, as
sum120.py (READY, region, Tor's heap outside, C heap, stacks, saves, updates,
internal RAM lowest), plus the #122 figures: the `cardbench` rows, every
`update` row's `card` record (per phase: total and card time), the cold
start's stage times and the decoder's backlog (`dl_live`), and the save
checks. Sizes, counts and times only; the capture stays private.

  python -B sum122.py PRIVATE/runs/RUN
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sum120  # noqa: E402


def main():
    run = Path(sys.argv[1])
    rs = list(sum120.rows(run / "device.uart"))
    out = {"run": run.name, "boots": []}
    for b in sum120.boots(rs):
        s = sum120.boot_summary(b)
        s.pop("dir_loaded", None)
        s["card_bench"] = [{k: v for k, v in r.items() if k != "event"} for p, r in b if r.get("event") == "card_bench"]
        s["card"] = [r.get("detail", {}).get("card") for p, r in b if r.get("event") == "update"]
        s["stream"] = [r.get("detail", {}).get("refresh_stream") for p, r in b if r.get("event") == "update"]
        st = [r for p, r in b if r.get("event") == "start_stages"]
        s["start_stages"] = [{"stage": x.get("stage"), "ms": x.get("ms"), "peak_before": x.get("peak_before")}
                             for x in (st[-1].get("stages", []) if st else [])]
        dl = [r for p, r in b if r.get("event") == "dl_live"]
        s["decoder_backlog_max"] = max((r.get("backlog", 0) for r in dl), default=None)
        s["body_bytes"] = max((r.get("bytes", 0) for r in dl), default=None)
        ck = [r.get("save_checks") for p, r in b if r.get("event") == "mem_tor" and r.get("save_checks")]
        s["save_checks_last"] = ck[-1] if ck else None
        s["compact_checked"] = [{"needed": r.get("needed"), "ms": r.get("ms")} for p, r in b
                                if r.get("event") == "dir_compact_checked"]
        s["panic"] = any("Guru Meditation" in json.dumps(r) for p, r in b)
        out["boots"].append(s)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
