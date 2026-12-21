"""#162 (LAB ONLY): sum161.py unchanged (board series for r161b).
#161 (LAB ONLY): as sum160.py, plus the `zstd_selftest` rows, every `dir_body` row (encoding, path, wire size of each
directory response), the consensus `req` encodings and `tor_stopped` after `torcancelat`. From sum160.py:
#160 (LAB ONLY): figures of a run's capture for the report: region peak and margin, refused/escapes and the refusal's
largest free block, the live activity labels at the region's peak, refresh stages, every stop with its steps, the raised
priorities and the save's longest stretches between looks at the stop, the save rows (slot/compact, save_gaps).

  python -B sum162.py CAPTURE [CAPTURE ...]
"""
import json
import sys

ACT = ("none", "download", "decode", "parse", "netdir_build", "refresh_apply", "netdir_swap", "save", "compact",
       "store", "circuit", "start", "idle")


def rows(path):
    for raw in open(path, "rb").read().decode("utf-8", "replace").splitlines():
        i = raw.find("{")
        if i < 0 or not raw[:i].strip().startswith("SG"):
            continue
        try:
            r = json.loads(raw[i:])
        except ValueError:
            continue
        r["_p"] = raw[:i].strip()
        yield r


def main():
    for path in sys.argv[1:]:
        print("==", path, "task_wdt", open(path, "rb").read().count(b"task_wdt: Task watchdog got triggered"))
        last_region, act_at_peak, peak_seen, bodies = None, {}, 0, []
        for r in rows(path):
            ev = r.get("event")
            if ev == "region" and r["_p"] == "SG130":
                last_region = r
                if r["peak_boot"] > peak_seen:
                    peak_seen = r["peak_boot"]
            elif ev == "act" and r.get("act") in ACT:
                act_at_peak[r["act"]] = (r["at_peak_b"], r["live_b"], r["peak_b"], r["refused"], r["refused_max"])
            elif ev == "update":
                d = r.get("detail", {})
                reg = r.get("res", {}).get("region", {})
                print("update", r.get("kind"), "largest_after", r.get("largest_after"), "refusal", reg.get("refusal"),
                      "rust_outside", reg.get("rust_outside"),
                      "stages", [(s["stage"], s["ms"], s["heap"], s["peak_before"]) for s in d.get("stages", [])])
            elif ev in ("tor_stop",):
                print("tor_stop ms", r.get("ms"), "raised", r.get("raised"), "prio", r.get("raised_prio"),
                      "steps", r.get("steps"), "gaps", json.dumps(r.get("save_gaps")))
            elif ev in ("dir_saved", "dir_save_cancelled", "dir_save_error", "dir_compact_saved"):
                c = r.get("compact")
                print(ev, "saved", {k: (r.get("saved") or {}).get(k) for k in ("generation", "slot", "ms", "readback_ms")},
                      "compact", c if not isinstance(c, dict) else {k: c.get(k) for k in ("error", "saved")},
                      "forced", r.get("forced"), "gaps", json.dumps(r.get("save_gaps")))
            elif ev in ("save_slot_done", "tor_ready", "dir_loaded", "start_work_released", "dir_save_asked",
                        "dir_update_asked"):
                keep = {k: r.get(k) for k in ("ms", "warm", "since_start_ms", "generation", "refresh_held", "body_cache")
                        if k in r}
                if ev == "dir_loaded":
                    ld = r.get("loaded") or {}
                    keep.update({"slot": ld.get("slot"), "gen": ld.get("generation"), "rejected": ld.get("rejected"),
                                 "compact": ld.get("compact")})
                print(ev, json.dumps(keep)[:400])
            elif ev in ("zstd_selftest", "zstd_selftest_asked"):
                print(ev, json.dumps({k: v for k, v in r.items() if k != "_p"}))
            elif ev == "dir_body":
                bodies.append((r.get("kind"), r.get("enc"), r.get("path"), r.get("wire"), r.get("clen"), r.get("ms")))
            elif ev in ("start_ceiling_exceeded", "tor_failed", "cancel_returned", "memory_back"):
                print(ev, json.dumps({k: v for k, v in r.items() if k not in ("_p", "res")})[:400])
            elif ev in ("tor_stopped", "arena_stop"):
                print(ev, json.dumps({k: v for k, v in r.items() if k != "_p"})[:300])
        kinds = {0: "consensus", 1: "certs", 2: "md", 3: "other"}
        from collections import Counter
        print("dir_body rows:", len(bodies), dict(Counter((kinds.get(k), e, p) for k, e, p, w, c, m in bodies)))
        for k, e, p, w, c, m in bodies:
            if k == 0 or k == 1:
                print("  body", kinds.get(k), e, p, "wire", w, "clen", c, "ms", m)
        zw = [w for k, e, p, w, c, m in bodies if k == 2 and e == "x-zstd" and w is not None]
        if zw:
            print("  md x-zstd wire: n", len(zw), "min", min(zw), "max", max(zw))
        if last_region:
            r = last_region
            print("region last: peak_boot", r["peak_boot"], "margin", r["len"] - r["peak_boot"], "refused", r["refused"],
                  "refused_size", r["refused_size"], "escaped", r["escaped"], "escaped_bytes", r["escaped_bytes"],
                  "below_reserve", r["below_reserve"], "largest_free", r["largest_free"], "stacks", r["stacks"])
        print("act at the region's peak (at_peak, live, peak, refused, refused_max):")
        for k, v in act_at_peak.items():
            print("  ", k, v)
        print("act sum at peak", sum(v[0] for v in act_at_peak.values()))


main()
