"""Focused #074 runner controls. No serial, radio, capture or network access."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

import infra_campaign as ic
import ps_campaign as pc
from ps_telemetry import interpret


class Ledger(unittest.TestCase):
    def test_single_admission(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            ic.init(root)
            with closing(ic.database(root)) as db:
                cid, = db.execute("SELECT id FROM campaign").fetchone()
            with self.assertRaisesRegex(ValueError, "wrong campaign or case"):
                ic.reserve(root, {"campaign": cid, "case": "ps-min"})
            with self.assertRaisesRegex(ValueError, "wrong campaign or case"):
                ic.reserve(root, {"campaign": "074-other", "case": ic.CASE})
            ic.reserve(root, {"campaign": cid, "case": ic.CASE})
            with self.assertRaisesRegex(ValueError, "spent"):
                ic.reserve(root, {"campaign": cid, "case": ic.CASE})
            with closing(ic.database(root)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM cases").fetchone()[0], 1)

    def test_closed_or_existing_ledgers(self):
        for name in (*ic.CLOSED, ic.LEDGER):
            with tempfile.TemporaryDirectory() as work:
                root = Path(work)
                (root/name).write_bytes(b"")
                with self.assertRaisesRegex(ValueError, "allocated"):
                    ic.init(root)


class Evidence(unittest.TestCase):
    def test_capture_filter_is_station_only(self):
        self.assertEqual(ic.capture_filter("aa:bb:cc:dd:ee:ff"), "ether host aa:bb:cc:dd:ee:ff")
        for bad in (None, "", "aa:bb:cc:dd:ee", "aa:bb:cc:dd:ee:ff or tcp", "AA:BB:CC:DD:EE:FF"):
            with self.assertRaises(ValueError):
                ic.capture_filter(bad)

    def test_reply_acknowledgement(self):
        row = lambda sender, ack: dict(sender=sender, ack=ack)
        self.assertFalse(ic.reply_acknowledged([row("board",1), row("peer",2), row("board",1)]))
        self.assertTrue(ic.reply_acknowledged([row("board",1), row("peer",2), row("board",2)]))

    def test_first_confirmed_receive_point(self):
        elf = pc.EXPECTED["ps-min"][1]
        raw, _ = pc.stored(pc.device_lines("ps-min", elf, 72))
        t = interpret(raw, "ps-min", elf)
        self.assertEqual(ic.receive_points(t["sg64"]), dict(present=[], first_confirmed=None))
        late = dict(missing=[p for p in ic.BYTE_POINTS if p not in ("SDIO byte", "netif byte")])
        self.assertEqual(ic.receive_points(late),
                         dict(present=["SDIO byte", "netif byte"], first_confirmed="SDIO byte"))
        self.assertEqual(ic.receive_points(None)["first_confirmed"], None)

    def test_profile_binding(self):
        with tempfile.TemporaryDirectory() as work:
            _, ids = pc.artifacts(Path(work), ic.PROFILE)
            self.assertEqual((ids["arti_runtime_probe.bin"], ids["arti_runtime_probe.elf"]), pc.EXPECTED["ps-min"])
            self.assertTrue(pc.binding_check(ic.PROFILE, ids["arti_runtime_probe.elf"])["checked"])


if __name__ == "__main__":
    unittest.main()
