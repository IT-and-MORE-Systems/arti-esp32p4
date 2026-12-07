"""Synthetic replay regressions; no device access or raw hardware replay.

Published JSONL records are wrapped in synthetic ROM/reset lines and paired with
fixture ELFs. These controls test validator behavior, not the physical #035 run.
"""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from hardware import replay

HERE = Path(__file__).resolve().parent


class SyntheticReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.images = {}
        self.rows = {}
        for mode in ("writer", "reader"):
            image = self.root / mode
            image.mkdir()
            elf = b"synthetic validator fixture ELF: " + mode.encode()
            (image / "arti_runtime_probe.elf").write_bytes(elf)
            rows = [json.loads(line) for line in (HERE / "evidence" / (mode + ".jsonl")).read_text().splitlines()]
            rows[0]["elf_sha256"] = hashlib.sha256(elf).hexdigest()
            self.images[mode], self.rows[mode] = image, rows
        self.writer_verdict = self.root / "writer-verdict.json"
        _, verdict = self.validate("writer")
        self.writer_verdict.write_text(json.dumps(verdict))

    def framed(self, mode, rows=None):
        rows = self.rows[mode] if rows is None else rows
        return b"ESP-ROM:esp32p4\nrst:0x1 (POWERON)\n" + b"".join(
            b"SG27 " + json.dumps(row, separators=(",", ":")).encode() + b"\n" for row in rows
        )

    def validate(self, mode, rows=None, raw=None):
        capture = self.root / (mode + ".raw")
        capture.write_bytes(self.framed(mode, rows) if raw is None else raw)
        return replay(mode, self.images[mode], capture, self.writer_verdict if mode == "reader" else None)

    def rejected(self, mode, change):
        rows = copy.deepcopy(self.rows[mode])
        change(rows)
        with self.assertRaises(ValueError):
            self.validate(mode, rows)

    @staticmethod
    def phase(rows, number):
        return next(row for row in rows if row["event"] == "phase" and row["phase"] == number)

    @staticmethod
    def event(rows, name):
        return next(row for row in rows if row["event"] == name)

    def test_synthetic_writer_and_reader_positive_controls(self):
        for mode in ("writer", "reader"):
            with self.subTest(mode=mode):
                rows, verdict = self.validate(mode)
                self.assertEqual(verdict["status"], "PASS")
                self.assertEqual(rows[-1]["alloc_fail"], 0)

    def test_rejects_panic_in_captured_tail_after_pass(self):
        for mode in ("writer", "reader"):
            for marker in (b"Guru Meditation", b"panic'ed", b"panicked at",
                           b"abort() was called", b"Stack canary watchpoint"):
                with self.subTest(mode=mode, marker=marker), self.assertRaises(ValueError):
                    self.validate(mode, raw=self.framed(mode) + marker + b"\n")

    def test_rejects_unterminated_capture(self):
        for mode in ("writer", "reader"):
            for raw in (self.framed(mode).rstrip(b"\n"), self.framed(mode) + b"partial UART line"):
                with self.subTest(mode=mode), self.assertRaises(ValueError):
                    self.validate(mode, raw=raw)

    def test_rejects_wrong_runtime_configuration_or_elf(self):
        for mode in ("writer", "reader"):
            for key, value in (("board", "other"), ("profile", "A"), ("cores", 1),
                               ("cpu_hz", 80000000), ("tick_hz", 1), ("revision", 301),
                               ("elf_sha256", "0" * 64)):
                with self.subTest(mode=mode, key=key):
                    self.rejected(mode, lambda rows: rows[0].update({key: value}))

    def test_rejects_missing_late_or_repeated_rom_banner(self):
        for mode in ("writer", "reader"):
            raw = self.framed(mode)
            variants = (
                raw.replace(b"ESP-ROM:esp32p4\n", b"", 1),
                raw.replace(b"ESP-ROM:esp32p4\n", b"", 1) + b"ESP-ROM:esp32p4\n",
                raw + b"ESP-ROM:esp32p4\nrst:0x1\n",
                raw + b"ESP-ROM:esp32c6\nrst:0x1\n",
            )
            for changed in variants:
                with self.subTest(mode=mode), self.assertRaises(ValueError):
                    self.validate(mode, raw=changed)

    def test_rejects_phase_sequence_cycle_core_and_clock_errors(self):
        for mode in ("writer", "reader"):
            changes = (
                lambda rows: self.phase(rows, 30).update(seq=99),
                lambda rows: self.phase(rows, 30).update(cycle=1),
                lambda rows: self.phase(rows, 20).update(core=0),
                lambda rows: self.phase(rows, 30).update(core=1),
                lambda rows: self.phase(rows, 34).update(us=0),
            )
            for index, change in enumerate(changes):
                with self.subTest(mode=mode, case=index):
                    self.rejected(mode, change)
        self.rejected("writer", lambda rows: self.phase(rows, 33).update(cycle=8))

    def test_rejects_invalid_resources_and_unreleased_tasks(self):
        for mode in ("writer", "reader"):
            changes = (
                lambda rows: self.phase(rows, 34).update(internal_stack=2),
                lambda rows: self.phase(rows, 34).update(stack_free_bytes=0),
                lambda rows: self.phase(rows, 34).update(tasks=0),
                lambda rows: self.phase(rows, 34).update(other_fail=1),
                lambda rows: self.phase(rows, 34)["internal"].__setitem__(0, -1),
                lambda rows: self.phase(rows, 34)["internal"].__setitem__(1, 999999999),
                lambda rows: self.phase(rows, 34)["psram"].__setitem__(2, 0),
                lambda rows: self.phase(rows, 34)["psram"].__setitem__(2, 999999999),
                lambda rows: self.phase(rows, 34)["psram"].__setitem__(3, 1),
                lambda rows: self.phase(rows, 6).update(tasks=99),
            )
            for index, change in enumerate(changes):
                with self.subTest(mode=mode, case=index):
                    self.rejected(mode, change)

    def test_rejects_missing_placement_or_timer_progress(self):
        for mode in ("writer", "reader"):
            for event, value in (("aligned_zeroed_realloc_placement", 0), ("timer_us", 1),
                                 ("timer_us", 2000001)):
                with self.subTest(mode=mode, event=event, value=value):
                    self.rejected(mode, lambda rows: self.event(rows, event).update(value=value))

    def test_rejects_reader_writes_and_changed_restart_fingerprint(self):
        self.rejected("reader", lambda rows: self.event(rows, "nvs_set_calls").update(value=1))
        self.rejected("reader", lambda rows: self.event(rows, "restart_fingerprint").update(value=0))

    def test_rejects_failed_result(self):
        for mode in ("writer", "reader"):
            with self.subTest(mode=mode):
                self.rejected(mode, lambda rows: rows[-1].update(status="FAIL"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
