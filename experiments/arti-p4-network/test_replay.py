"""Negative controls replay the real positive and identity-negative captures."""
from pathlib import Path
import json
import tempfile
import sys
import shutil
from replay import validate

def run(folder, positive, negative):
    def rejected(label, image, data, case):
        try:
            validate(image, data, case)
        except (ValueError, KeyError):
            print("REJECT", label)
            return
        raise AssertionError(label)
    pos = positive.read_bytes()
    neg = negative.read_bytes()
    validate(folder, pos, "positive")
    auth = next(line for line in pos.splitlines(keepends=True) if b"CHANNEL_AUTHENTICATED" in line)
    worker = next(line for line in pos.splitlines(keepends=True) if b"owned_workers" in line)
    rejected("missing authentication", folder, pos.replace(auth,b""), "positive")
    rejected("missing link phase", folder, b"".join(l for l in pos.splitlines(keepends=True) if b'"link_progress","value":2' not in l), "positive")
    rejected("late publication after identity rejection", folder, neg.replace(worker, auth + worker) if worker in neg else neg + auth, "identity")
    rejected("late publication after cancellation", folder, pos.replace(auth,b'SG27 {"event":"pending_loss_requested","value":1}\n' + auth), "positive")
    rejected("missing descriptor retirement", folder, pos.replace(worker,b""), "positive")
    rejected("unrecognized flow record", folder, pos + b'SG27 {"event":"unexpected_flow","value":1}\n', "positive")
    with tempfile.TemporaryDirectory() as name:
        image = Path(name)
        shutil.copyfile(folder / "arti_runtime_probe.bin",image / "arti_runtime_probe.bin")
        (image / "arti_runtime_probe.elf").write_bytes(b"swapped")
        rejected("wrong artifact identity",image,pos,"positive")

def resource_mutations(capture):
    """Mutate actual matched records in memory, retaining all unrelated phases."""
    lines = capture.splitlines()
    def locate(event, phase=None):
        for i, line in enumerate(lines):
            if line.startswith((b"{", b"SG27 {")):
                r = json.loads(line.removeprefix(b"SG27 "))
                if r.get("event") == event and (phase is None or r.get("phase") == phase):
                    return i
        raise AssertionError(event)
    def change(index, mutate):
        row = json.loads(lines[index].removeprefix(b"SG27 "))
        mutate(row)
        altered = lines.copy()
        prefix = b"SG27 " if lines[index].startswith(b"SG27 ") else b""
        altered[index] = prefix + json.dumps(row).encode()
        return b"\n".join(altered)
    first, retired, final = (locate("phase", n) for n in (1,5,6))
    def omit_phase(index):
        reduced = lines[:index] + lines[index+1:]
        for n in range(index, len(reduced)):
            if reduced[n].startswith(b"{"):
                row = json.loads(reduced[n])
                if row.get("event") == "phase":
                    row["seq"] -= 1
                    reduced[n] = json.dumps(row).encode()
        return b"\n".join(reduced)
    yield "missing renumbered phase 5", omit_phase(retired)
    later = [i for i in range(retired+1, final) if lines[i].startswith(b"{") and
             json.loads(lines[i]).get("phase") == 5]
    if later:
        yield "missing second renumbered phase 5", omit_phase(later[0])
    moved = lines.copy()
    moved[retired-1], moved[retired] = moved[retired], moved[retired-1]
    yield "phase 5 before worker acknowledgement", b"\n".join(moved)
    for key, value in (("seq",True),("cycle",False),("core",2),("internal_stack",False),
                       ("stack_free_bytes",0),("tasks",-1),("us",-1),("other_fail",1)):
        yield "invalid phase " + key, change(first, lambda r:r.update({key:value}))
    yield "missing phase field", change(first, lambda r:r.pop("tasks"))
    yield "nonmonotonic phase time", change(final, lambda r:r.update(us=1))
    for key in ("internal","psram"):
        for label, slot, value in (("negative free",0,-1),("minimum exceeds free",1,2**40),
                                  ("oversized largest block",2,2**40),("allocation failure",3,1),
                                  ("boolean allocation counter",3,False)):
            yield key + " " + label, change(first, lambda r:r[key].__setitem__(slot,value))
    idx = locate("retire_us")
    yield "missing retire_us value", change(idx, lambda r:r.pop("value"))
    for value in (False,-1,1.25,None):
        yield "invalid retire_us " + repr(value), change(idx, lambda r:r.update(value=value))
    if any(b'"dma_free"' in line for line in lines):
        yield "out-of-range DMA largest", change(locate("dma_largest"), lambda r:r.update(value=2**40))
        yield "boolean DMA minimum", change(locate("dma_min"), lambda r:r.update(value=False))
        block = locate("resource_phase")
        yield "missing DMA block", b"\n".join(lines[:block] + lines[locate("resolver_rejected"):])
        yield "invented phase-5 DMA block", b"\n".join(lines[:retired+1] + lines[block:block+4] + lines[retired+1:])
        moved = lines.copy()
        moved[block+1], moved[block+2] = moved[block+2], moved[block+1]
        yield "DMA fields out of order", b"\n".join(moved)
        stacks = [i for i,l in enumerate(lines) if l.startswith(b"SG52 STACK 1 ")]
        yield "missing task stack", b"\n".join(lines[:stacks[0]] + lines[stacks[0]+1:])
        moved = lines.copy()
        moved[stacks[1]] = moved[stacks[0]]
        yield "duplicate task stack", b"\n".join(moved)

def concurrent_dma_free(folder, capture):
    """Synthetic final DMA block derived from the recorded channel-loss timeout."""
    lines = capture.splitlines()
    start = lines.index(b'SG27 {"event":"resource_phase","value":6}')
    for offset, (event, value) in enumerate((
        ("dma_free", 210000), ("dma_largest", 220000), ("dma_min", 208332),
    ), 1):
        row = json.loads(lines[start + offset].removeprefix(b"SG27 "))
        assert row["event"] == event
        row["value"] = value
        lines[start + offset] = b"SG27 " + json.dumps(row).encode()
    result = validate(folder, b"\n".join(lines), "channel-loss-timeout")
    assert result["outcome"] == "reconnect-link-timeout"
    print("synthetic concurrent DMA free:", result["outcome"])

def resource_controls(folder, capture, case):
    count = 0
    for label, data in resource_mutations(capture):
        try:
            validate(folder, data, case)
        except ValueError:
            count += 1
        else:
            raise AssertionError("accepted " + label)
    print(f"REJECT {count} resource controls ({case})")

def fatal_controls(folder, capture):
    lines = capture.splitlines()
    for label, altered in (
        ("fatal without second snapshot", [l for l in lines if not (l.startswith(b"{") and json.loads(l).get("phase") == 2)]),
        ("fatal without second DMA record", [l for l in lines if l != b'SG27 {"event":"resource_phase","value":2}']),
        ("fatal with trailing resource record", lines + [b'SG27 {"event":"resource_phase","value":6}']),
    ):
        try:
            validate(folder, b"\n".join(altered), "fault")
        except ValueError:
            print("REJECT", label)
        else:
            raise AssertionError(label)

if __name__ == "__main__":
    run(*(Path(s) for s in sys.argv[1:]))
