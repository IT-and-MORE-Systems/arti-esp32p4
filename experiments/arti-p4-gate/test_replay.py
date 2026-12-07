"""Replay the published stream with isolated adversarial edits to measured rows."""
import json
from pathlib import Path
import tempfile
import unittest

from board import replay


class TimingReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.image = Path(self.temp.name)
        elf = self.image / "arti_runtime_probe.elf"
        elf.write_bytes(b"synthetic replay control")
        import hashlib
        raw = (Path(__file__).parent / "evidence/ordinary.raw").read_bytes()
        self.lines = raw.splitlines(keepends=True)
        for i,line in enumerate(self.lines):
            if b"SG27 {" in line and json.loads(line.split(b"SG27 ",1)[1])["event"] == "boot":
                self.lines[i] = line.replace(json.loads(line.split(b"SG27 ",1)[1])["elf_sha256"].encode(),
                                             hashlib.sha256(elf.read_bytes()).hexdigest().encode())
        replay("ordinary",self.image,b"".join(self.lines))

    def reject(self, change):
        for i,line in enumerate(self.lines):
            if b"SG27 {" not in line:
                continue
            row = json.loads(line.split(b"SG27 ",1)[1])
            if row["event"] == "trial":
                change(row)
                self.lines[i] = b"SG27 " + json.dumps(row).encode() + b"\n"
                break
        with self.assertRaises(ValueError):
            replay("ordinary",self.image,b"".join(self.lines))

    def test_false_overlap(self):
        self.reject(lambda r:r.update(set_exit=r["call"],overlap=True))

    def test_invalid_order(self):
        self.reject(lambda r:r.update(returned=r["call"]-1))

    def test_stale_success(self):
        self.reject(lambda r:r.update(admitted=True))

    def test_deadline(self):
        self.reject(lambda r:r.update(completed=r["due"]+500001))

    def test_tail_and_completeness(self):
        raw = b"".join(self.lines)
        for broken in (raw+b"Guru Meditation\n",raw.rstrip(),raw+b"SG27 partial\n"):
            with self.assertRaises(ValueError):
                replay("ordinary",self.image,broken)


if __name__ == "__main__":
    unittest.main()
