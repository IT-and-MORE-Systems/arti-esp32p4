"""Independently replay full UART, component updates, generation transitions and timing."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arti-p4-state"))
from hardware import layout, parse_run, require, validate_phases


def verify_rows(rows, mode):
    phases = [r for r in rows if r["event"] == "phase"]
    validate_phases(phases, [(1,0),(20,0),(2,0),(30,0),(34,0),(31,0),(32,0),(6,0)])
    sequence = ["boot","phase","aligned_zeroed_realloc_placement","phase","timer_us","phase",
                "sqlite_external_arena","migration_mode","phase","phase","provider_denials","phase",
                *(["trial"]*12),"peak_slots","peak_jobs","peak_payload_bytes","drain_us","nvs_set_calls",
                "external_set_buffers","join","phase","sqlite_nomem","phase","result"]
    require([r["event"] for r in rows] == sequence, "measurement sequence")
    baseline = phases[0]["tasks"]
    require([phases[i]["tasks"] for i in [1,5,6,7]] ==
            [baseline+1,baseline+3,baseline+1,baseline], "worker lifecycle")
    events = {r["event"]:r["value"] for r in rows if "value" in r}
    require(events["migration_mode"] == int(mode == "migrate") and events["provider_denials"] == 2
            and events["sqlite_nomem"] == 0 and events["sqlite_external_arena"] == 1572864
            and events["aligned_zeroed_realloc_placement"] == 1, "profile or placement")
    require(40000 <= events["timer_us"] <= 2000000 and events["peak_slots"] == 6 and
            1 <= events["peak_jobs"] <= 3 and 0 < events["peak_payload_bytes"] <= 65536 and
            events["external_set_buffers"] == events["nvs_set_calls"] == (16 if mode == "migrate" else 12) and events["drain_us"] > 0,
            "bounded resources or durable writes")
    join = next(r["placement"] for r in rows if r["event"] == "join")
    require(join[:2]==[1,5] and 0<join[2]<=8192,"cleanup thread placement")
    live = list(range(1,7))
    previous = phases[5]["us"]
    maxima = {}
    missed = []
    overlap_paths = set()
    progress_paths = set()
    revisions = []
    trials = [r for r in rows if r["event"] == "trial"]
    for i,r in enumerate(trials,1):
        require(r["trial"] == i and r["guard"] is (i%2 == 1), "path or trial")
        require(r["generation"] == live.pop(0) and r["siblings"] == live
                and r["replacement"] == 6+i and r["active_after"] == 6, "collateral cancellation or stale slot")
        live.append(r["replacement"])
        if r["guard"]:
            revisions.append(r["revision"])
        else:
            require(r["revision"]==0, "typed timeout path")
        start,enter,end,due,call,ret,done,physical = (r[k] for k in
            ["start","set_enter","set_exit","due","call","returned","completed","physical"])
        require(previous<=start<=enter<end<=physical<=phases[6]["us"] and due==enter+30000
                and due<=call<=ret<=done<=r["sibling_time"]<=physical,"timestamp order")
        previous=physical
        overlap = enter<=call<end
        require(r["overlap"] is overlap and r["write_ok"] is True and r["cancelled"] is True
                and r["after"]==5 and r["before"]%5==0 and 63000<=r["set_bytes"]<=66000,"operation or physical outcome")
        if overlap:
            overlap_paths.add(r["guard"])
        else:
            missed.append(i)
        ticks=r["ticks"]
        require(type(ticks) is list and 0<len(ticks)==r["beats"]<=128,"heartbeat trace")
        times=[start,*ticks,physical]
        gaps=[b-a for a,b in zip(times,times[1:])]
        require(min(gaps)>=0 and max(gaps)==r["max_gap"]<=500000,"heartbeat gap")
        require(r["before"]==5*sum(t<=call for t in ticks), "sibling deliveries per heartbeat")
        if r["sibling_time"]<end:
            progress_paths.add(r["guard"])
        if r["before"]:
            require(enter<=r["progress_time"]<=call,"sibling progress timing")
        else:
            require(r["progress_time"]==0 and call>=due,"missed progress")
        require(done-due<=500000 and r["query_us"]>=0 and 0<r["runtime_stack"]<=24576,
                "planned cancellation deadline or executor stack")
        core,prio,stack,internal,heap,psram=r["worker"]
        require((core,prio,internal)==(0,3,1) and 0<stack<=16384 and heap>0 and psram>0,"physical worker")
        for key,value in {"set_us":end-enter,"call_us":ret-call,"wait_us":done-call,
                          "request_late_us":call-due,"planned_completion_us":done-due,
                          "heartbeat_gap_us":max(gaps),"query_us":r["query_us"]}.items():
            maxima[key]=max(maxima.get(key,0),value)
    require(overlap_paths==progress_paths=={True,False} and all(b==a+1 for a,b in zip(revisions,revisions[1:])),
            "changed paths and real overlap")
    return {"mode":mode,"status":"PASS","trials":len(trials),"missed_overlap":missed,"max_us":maxima,
            "set_bytes":[min(r["set_bytes"] for r in trials),max(r["set_bytes"] for r in trials)],
            "worker_stack_min":min(r["worker"][2] for r in trials),
            "runtime_stack_min":min(r["runtime_stack"] for r in trials),"cleanup_thread":join,
            "first_guard_revision":revisions[0],"last_guard_revision":revisions[-1],"metrics":events}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["migrate","ordinary"])
    parser.add_argument("image",type=Path)
    parser.add_argument("raw",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--experiment", choices=["043", "045"], default="043")
    args=parser.parse_args()
    if args.experiment == "045" and args.mode != "ordinary":
        parser.error("#045 has only an ordinary image")
    layout(args.image)
    raw=args.raw.read_bytes()
    rows=parse_run(args.image,raw,args.experiment)
    result=verify_rows(rows,args.mode)
    result.update(serial_sha256=hashlib.sha256(raw).hexdigest(),elf_sha256=rows[0]["elf_sha256"])
    args.output.mkdir(parents=True,exist_ok=False)
    (args.output/"records.jsonl").write_text("".join(json.dumps(r,separators=(",",":"))+"\n" for r in rows),newline="\n")
    (args.output/"verdict.json").write_text(json.dumps(result,indent=2)+"\n",newline="\n")
    print(json.dumps(result))


if __name__=="__main__":
    main()
