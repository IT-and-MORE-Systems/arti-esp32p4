"""Negative controls replay the real positive and identity-negative captures."""
from pathlib import Path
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

if __name__ == "__main__":
    run(*(Path(s) for s in sys.argv[1:]))
