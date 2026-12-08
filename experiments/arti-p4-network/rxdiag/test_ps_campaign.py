"""Focused #072 runner controls. No serial, radio or capture access."""
from contextlib import closing
from pathlib import Path
import tempfile
import time
import unittest

import ps_campaign as pc
from ps_telemetry import interpret


def ledger():
    work = tempfile.TemporaryDirectory()
    root = Path(work.name)
    pc.init(root)
    with closing(pc.database(root)) as db:
        cid, = db.execute("SELECT id FROM campaign").fetchone()
    return work, root, cid


def gate(root, proceed):
    with closing(pc.database(root)) as db, db:
        db.execute("INSERT INTO gate VALUES('ps-min','x',?,?)", (proceed, time.time()))


class Ledger(unittest.TestCase):
    def test_order_single_use_and_progression_gate(self):
        work, root, cid = ledger()
        with work:
            m = lambda case: {"campaign": cid, "case": case}
            for case in ("ps-none",):
                with self.assertRaisesRegex(ValueError, "order"):
                    pc.reserve(root, m(case))
            pc.reserve(root, m("ps-min"))
            with self.assertRaisesRegex(ValueError, "order"):
                pc.reserve(root, m("ps-min"))
            with self.assertRaisesRegex(ValueError, "progression"):
                pc.reserve(root, m("ps-none"))
            with self.assertRaisesRegex(ValueError, "wrong campaign"):
                pc.reserve(root, {"campaign": "072-other", "case": "ps-none"})
            gate(root, 1)
            pc.reserve(root, m("ps-none"))
            for case in pc.EXPECTED:
                with self.assertRaises(ValueError):
                    pc.reserve(root, m(case))
            with closing(pc.database(root)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM cases").fetchone()[0], 2)

    def test_stop_decision_is_final(self):
        work, root, cid = ledger()
        with work:
            pc.reserve(root, {"campaign": cid, "case": "ps-min"})
            gate(root, 0)
            with self.assertRaisesRegex(ValueError, "progression"):
                pc.reserve(root, {"campaign": cid, "case": "ps-none"})
            with self.assertRaises(Exception):
                gate(root, 1)

    def test_closed_or_existing_ledgers(self):
        for name in (*pc.CLOSED, pc.LEDGER):
            with tempfile.TemporaryDirectory() as work:
                root = Path(work)
                (root/name).write_bytes(b"")
                with self.assertRaisesRegex(ValueError, "allocated"):
                    pc.init(root)


class Bindings(unittest.TestCase):
    def test_review_070_profiles_and_telemetry(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for case in pc.EXPECTED:
                matched, ids = pc.artifacts(root, case)
                self.assertEqual(ids["arti_runtime_probe.elf"], pc.EXPECTED[case][1])
                self.assertTrue(pc.binding_check(case, ids["arti_runtime_probe.elf"])["checked"])
            target = root/"matched/ps-none/arti_runtime_probe.bin"
            target.write_bytes((root/"matched/ps-min/arti_runtime_probe.bin").read_bytes())
            with self.assertRaisesRegex(ValueError, "differs"):
                pc.artifacts(root, "ps-none")

    def test_stored_transcripts(self):
        elf = pc.EXPECTED["ps-min"][1]
        raw, receipt = pc.stored(pc.device_lines("ps-min", elf))
        self.assertTrue(raw.startswith(b'{"boot_elf": "' + elf.encode()))
        self.assertEqual(receipt["terminal_basis"], "device-result")
        r = interpret(raw, "ps-min", elf)
        self.assertEqual((r["issues"], r["image"], r["terminal"], r["retirement"], r["restoration"]),
                         ([], "VERIFIED", "MATCH", "RESOLVED", "VERIFIED"))
        self.assertTrue(interpret(raw, "ps-none", elf)["issues"])
        lines = pc.device_lines("ps-min", elf)
        with self.assertRaisesRegex(ValueError, "unordered"):
            pc.stored([lines[0], lines[3]])
        deadline, receipt = pc.stored(lines[:-1] + [b'SG27 {"event":"result","status":"FAIL","reason":"deadline"}'])
        r = interpret(deadline, "ps-min", elf)
        self.assertIn("device deadline or invalid terminal record", r["issues"])
        self.assertEqual(r["terminal"], "MISMATCH")


class Verdicts(unittest.TestCase):
    def test_progression_requires_each_condition(self):
        good = dict(image="VERIFIED", retirement="RESOLVED", restoration="VERIFIED",
                    recovery="PASS", terminal="MATCH")
        analysis = lambda verdicts, issues=(): dict(verdicts=verdicts, telemetry=dict(issues=list(issues)))
        self.assertTrue(pc.proceed(analysis(good)))
        for key, value in (("image","UNVERIFIED"),("retirement","UNRESOLVED"),("retirement","UNKNOWN"),
                           ("restoration","UNVERIFIED"),("restoration","UNNEEDED"),
                           ("recovery","UNVERIFIED"),("terminal","MISMATCH")):
            self.assertFalse(pc.proceed(analysis(dict(good, **{key: value}))), (key, value))
        # Every selected verdict passes, but telemetry reports an explicit issue.
        self.assertFalse(pc.proceed(analysis(good, ["missing, duplicate or contradictory SG64 RX_RESULT"])))

    def test_contradictory_terminal_blocks_progression(self):
        elf = pc.EXPECTED["ps-min"][1]
        lines = pc.device_lines("ps-min", elf)
        for record in (b'SG27 {"event":"result","status":"FAIL","rc":0,"alloc_fail":0}',
                       b'SG27 {"event":"result","status":"OK","rc":0,"alloc_fail":0}',
                       b'SG27 {"event":"result","status":"FAIL","rc":0,"alloc_fail":3}'):
            raw, _ = pc.stored(lines[:-1] + [record])
            t = interpret(raw, "ps-min", elf)
            verdicts = dict(image=t["image"], retirement=t["retirement"], restoration=t["restoration"],
                            recovery="PASS", terminal=t["terminal"])
            self.assertTrue(t["issues"], record)
            self.assertFalse(pc.proceed(dict(verdicts=verdicts, telemetry=t)), record)

    def test_openings_count_board_syn_streams(self):
        row = lambda sender, stream, flags: dict(sender=sender, stream=stream, flags=flags)
        timeline = [row("board",0,0x02), row("board",0,0x02), row("peer",0,0x12),
                    row("board",0,0x10), row("board",1,0x02), row("peer",2,0x02)]
        self.assertEqual(pc.openings(timeline), 2)
        self.assertEqual(pc.openings([]), 0)


if __name__ == "__main__":
    unittest.main()
