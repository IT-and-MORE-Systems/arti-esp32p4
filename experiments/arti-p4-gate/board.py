"""Identify COM8, explicitly initialize its laboratory partition, install, or replay."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-state"))
from hardware import FILES, capture, layout, parse_run, require, validate_phases

OLD_APP = "2a00049561fe4a3a338ec47c505aee047fd6f7836af068404e4920bf2330ad9d"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(mode, image, out, old_image):
    desc = layout(image)

    def esp(name, *arguments):
        dest = out / (name + ".log")
        with dest.open("xb") as log:
            subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32p4", "-p", "COM8",
                            "-b", "921600", "--after", "no-reset", *arguments],
                           cwd=image, stdout=log, stderr=subprocess.STDOUT, check=True)
        return dest.read_text(errors="replace")

    for action in ["chip-id", "flash-id"]:
        result = esp(action, action)
        require("ESP32-P4 (revision v1.3)" in result, "chip revision")
        if action == "flash-id":
            require("Detected flash size: 32MB" in result, "flash size")
    esp("layout", "verify-flash", "0x8000", FILES["0x8000"])
    if mode == "initialize":
        require(old_image and digest(old_image) == OLD_APP, "expected #035 recovery app")
        esp("previous", "verify-flash", "0x10000", str(old_image.resolve()))
        backup = out / "private-tor-state.bin"
        esp("preserve", "read-flash", "0x810000", "0x40000", str(backup))
        require(backup.stat().st_size == 0x40000, "incomplete partition backup")
        esp("preserve-verify", "verify-flash", "0x810000", str(backup))
        (out / "private-tor-state.sha256").write_text(digest(backup) + "\n")
        esp("explicit-init", "erase-region", "0x810000", "0x40000")
        blank = out / "blank.bin"
        blank.write_bytes(b"\xff" * 0x40000)
        esp("verify-empty", "verify-flash", "0x810000", str(blank))
    log = esp("install", "write-flash", *desc["write_flash_args"], "0x10000", FILES["0x10000"])
    require("Hash of data verified" in log, "app verification")
    capture(out / "serial.raw")


def replay(mode, image, raw):
    rows = parse_run(image, raw, "039")
    phases = [r for r in rows if r["event"] == "phase"]
    validate_phases(phases, [(1,0),(20,0),(2,0),(30,0),(34,0),(31,0),(32,0),(6,0)])
    sequence = ["boot","phase","aligned_zeroed_realloc_placement","phase","timer_us","phase",
                "sqlite_external_arena","provision_mode","phase","phase","provider_denials","phase",
                *(["trial"] * 12),"peak_jobs","peak_payload_bytes","join_us","nvs_set_calls",
                "external_set_buffers","phase","sqlite_nomem","phase","result"]
    require([r["event"] for r in rows] == sequence, "incomplete or reordered measurement stream")
    baseline = phases[0]["tasks"]
    require([phases[i]["tasks"] for i in (5,6,7)] == [baseline+2,baseline+1,baseline],
            "persistence or runtime worker cleanup")
    events = {r["event"]: r["value"] for r in rows if "value" in r}
    require(len(events) == sum("value" in r for r in rows), "duplicate metric")
    provision = mode == "initialize"
    expected = {"provision_mode": int(provision), "provider_denials": 2, "aligned_zeroed_realloc_placement": 1,
                "sqlite_nomem": 0, "sqlite_external_arena": 1572864, "peak_jobs": 1,
                "nvs_set_calls": 18 if provision else 12, "external_set_buffers": 16 if provision else 12}
    require(all(events.get(k) == v for k,v in expected.items()), "resource or state verdict")
    require(40000 <= events["timer_us"] <= 2000000 and 0 < events["peak_payload_bytes"] <= 16384
            and events["join_us"] >= 0, "runtime, payload or cleanup")
    trials = [r for r in rows if r["event"] == "trial"]
    require(len(trials) == 12, "trial count")
    prior = phases[5]["us"]
    missed = []
    metrics = {k: [] for k in ("set_us","call_us","wait_us","late_us","due_wait_us","query_us")}
    for i,r in enumerate(trials, 1):
        require((r["trial"],r["generation"]) == (i,i+1), "trial lifecycle")
        enter, end, due, call, ret, done = (r[k] for k in ("set_enter","set_exit","due","call","returned","completed"))
        require(prior <= enter < end and due == enter + 30000 and due <= call <= ret <= done
                and max(end,done) <= phases[6]["us"], "invalid timing order")
        prior = max(end,done)
        overlap = enter <= call < end
        require(r["overlap"] is overlap, "false overlap")
        if not overlap:
            missed.append(i)
        require(r["revision"] == trials[0]["revision"] + i - 1 and r["revision"] >= i, "durable revision")
        require(r["write_ok"] is True and r["healthy"] is True and r["cancelled"] is True
                and r["wait_cancelled"] is True and r["admitted"] is False and r["count"] == 1, "stale success")
        core,priority,margin,internal_stack,internal,psram = r["worker"]
        require((core,priority,internal_stack)==(0,3,1) and 0 < margin <= 16384 and internal>0 and psram>0,
                "worker configuration")
        for key,value in zip(metrics,(end-enter,ret-call,done-call,call-due,done-due,r["query_us"])):
            require(type(value) is int and value>=0, "invalid duration")
            metrics[key].append(value)
    require(len(missed)<len(trials), "no real flash overlap")
    require(max(metrics["due_wait_us"])<=500000, "planned cancellation deadline exceeded")
    return rows, {"mode":mode,"status":"PASS","trials":len(trials),"missed_overlap":missed,
                  "max_us":{k:max(v) for k,v in metrics.items()},"elf_sha256":rows[0]["elf_sha256"],
                  "serial_sha256":hashlib.sha256(raw).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["initialize","ordinary"])
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--previous-app", type=Path)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    image, out = args.image.resolve(), args.output.resolve()
    layout(image)
    out.mkdir(parents=True, exist_ok=False)
    if not args.replay:
        install(args.mode,image,out,args.previous_app)
    rows, verdict = replay(args.mode,image,(args.replay or out / "serial.raw").read_bytes())
    (out / "records.jsonl").write_text("".join(json.dumps(r,separators=(",",":"))+"\n" for r in rows),newline="\n")
    (out / "verdict.json").write_text(json.dumps(verdict,indent=2)+"\n",newline="\n")
    print(json.dumps(verdict))


if __name__ == "__main__":
    main()
