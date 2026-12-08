"""Focused #076 runner controls. No serial, radio, capture or network access."""
from contextlib import closing
from pathlib import Path
import shutil
import tempfile
import threading
import unittest

import infra_cases as ic
from channel_fixture import complete_events


def ledger(work):
    root = Path(work)
    ic.init(root)
    with closing(ic.database(root)) as db:
        cid, = db.execute("SELECT id FROM campaign").fetchone()
    return root, cid


def manifest(cid, case):
    return {"campaign": cid, "case": case}


class Ledger(unittest.TestCase):
    def test_order_budget_and_single_attempt(self):
        with tempfile.TemporaryDirectory() as work:
            root, cid = ledger(work)
            for early in ("linger", "channel-loss"):
                with self.assertRaisesRegex(ValueError, "case order"):
                    ic.reserve(root, manifest(cid, early))
            with self.assertRaisesRegex(ValueError, "outside"):
                ic.reserve(root, manifest(cid, "positive"))
            with self.assertRaisesRegex(ValueError, "wrong campaign"):
                ic.reserve(root, manifest("076-other", "held"))
            ic.reserve(root, manifest(cid, "held"))
            with self.assertRaisesRegex(ValueError, "already attempted"):
                ic.reserve(root, manifest(cid, "held"))
            # The next case needs the previous outcome first.
            with self.assertRaisesRegex(ValueError, "case order"):
                ic.reserve(root, manifest(cid, "linger"))
            self.assertIsNone(ic.conclude(root, "held", True, True))
            ic.reserve(root, manifest(cid, "linger"))
            self.assertIsNone(ic.conclude(root, "linger", True, True))
            ic.reserve(root, manifest(cid, "channel-loss"))
            ic.conclude(root, "channel-loss", True, None)
            with closing(ic.database(root)) as db:
                legs, = db.execute("SELECT SUM(legs) FROM cases").fetchone()
                self.assertEqual(legs, ic.MAXIMUM)
                with self.assertRaises(Exception):  # Schema refuses a third leg count or a new case.
                    db.execute("INSERT INTO cases VALUES('held2','x',2,0)")
                with self.assertRaises(Exception):
                    db.execute("INSERT INTO cases VALUES('held','x',3,0)")

    def test_closed_or_existing_ledgers(self):
        for name in (*ic.CLOSED, ic.LEDGER):
            with tempfile.TemporaryDirectory() as work:
                root = Path(work)
                (root/name).write_bytes(b"")
                with self.assertRaisesRegex(ValueError, "allocated"):
                    ic.init(root)

    def test_outcome_needs_reservation(self):
        with tempfile.TemporaryDirectory() as work:
            root, _ = ledger(work)
            with self.assertRaisesRegex(ValueError, "without reservation"):
                ic.conclude(root, "held", True, True)


class StopRules(unittest.TestCase):
    def run_until(self, root, cid, outcomes):
        reasons = []
        for case, recovered, prepared in outcomes:
            ic.reserve(root, manifest(cid, case))
            reasons.append(ic.conclude(root, case, recovered, prepared))
        return reasons

    def test_failed_preparation_halts_and_keeps_admissions(self):
        with tempfile.TemporaryDirectory() as work:
            root, cid = ledger(work)
            reason, = self.run_until(root, cid, [("held", True, False)])
            self.assertIn("preparation echo failed", reason)
            with self.assertRaisesRegex(ValueError, "halted"):
                ic.reserve(root, manifest(cid, "linger"))
            with closing(ic.database(root)) as db:
                self.assertEqual(db.execute("SELECT SUM(legs) FROM cases").fetchone()[0], 2)

    def test_linger_preparation_failure_halts_channel_loss(self):
        with tempfile.TemporaryDirectory() as work:
            root, cid = ledger(work)
            self.run_until(root, cid, [("held", True, True), ("linger", True, False)])
            with self.assertRaisesRegex(ValueError, "halted"):
                ic.reserve(root, manifest(cid, "channel-loss"))

    def test_failed_recovery_halts_everything(self):
        with tempfile.TemporaryDirectory() as work:
            root, cid = ledger(work)
            reason, = self.run_until(root, cid, [("held", False, True)])
            self.assertIn("recovery", reason)
            with self.assertRaisesRegex(ValueError, "halted"):
                ic.reserve(root, manifest(cid, "linger"))

    def test_failure_after_preparation_continues(self):
        # A device FAIL after the preparation echo is recorded by the caller; only
        # recovery and preparation decide the stop rules.
        with tempfile.TemporaryDirectory() as work:
            root, cid = ledger(work)
            self.assertEqual(self.run_until(root, cid, [("held", True, True), ("linger", True, True)]), [None, None])
            ic.reserve(root, manifest(cid, "channel-loss"))

    def test_runner_halt_blocks(self):
        with tempfile.TemporaryDirectory() as work:
            root, cid = ledger(work)
            ic.halt(root, "held: runner stopped")
            with self.assertRaisesRegex(ValueError, "halted"):
                ic.reserve(root, manifest(cid, "held"))

    def test_preparation_evidence(self):
        ready = [("stress_ready_rc", 0)]
        self.assertTrue(ic.prepared_from("held", ready, ["accept", "prepared"]))
        self.assertFalse(ic.prepared_from("held", ready, ["accept"]))
        self.assertFalse(ic.prepared_from("linger", [("stress_ready_rc", 1)], ["accept", "prepared"]))
        self.assertIsNone(ic.prepared_from("channel-loss", ready, []))


class Images(unittest.TestCase):
    def test_archived_images_verify(self):
        with tempfile.TemporaryDirectory() as work:
            for case in ic.ORDER:
                matched, ids = ic.images(Path(work), case)
                self.assertEqual((ids["arti_runtime_probe.bin"], ids["arti_runtime_probe.elf"]), ic.IMAGES[case][3:])

    def test_wrong_image_refused(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            held, _ = ic.images(root, "held")
            linger, _ = ic.images(root, "linger")
            # The held directory holding the linger image.
            for name in ("arti_runtime_probe.bin", "arti_runtime_probe.elf"):
                shutil.copy(linger/name, held/name)
            with self.assertRaisesRegex(ValueError, "matched directory differs|unexpected"):
                ic.images(root, "held")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                ic.check_image(held, "held")

    def test_tampered_application_refused(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            matched, _ = ic.images(root, "channel-loss")
            app = bytearray((matched/"arti_runtime_probe.bin").read_bytes())
            app[0xb0] ^= 1
            (matched/"arti_runtime_probe.bin").write_bytes(app)
            with self.assertRaises(ValueError):
                ic.check_image(matched, "channel-loss")


class Release(unittest.TestCase):
    def test_station_loss_event_releases_first_leg(self):
        loss = threading.Event()
        release = ic.release_condition(loss)
        self.assertFalse(release(0.0))
        receipt = {"terminal_basis": None}
        receive = ic.receiver(receipt, loss)
        receive(b'SG27 {"event":"station_reconnected","value":1}')
        self.assertFalse(release(0.0))
        receive(b'SG27 {"event":"station_loss_observed","value":0}')
        self.assertFalse(release(0.0))
        self.assertEqual(receive(b'SG27 {"event":"station_loss_observed","value":1}'),
                         'SG27 {"event":"station_loss_observed","value":1}')
        self.assertTrue(release(0.0))

    def test_both_release_paths_are_complete_fixture_sequences(self):
        positive = ["accept", "offered", "netinfo", "closed"]
        self.assertTrue(complete_events("channel-loss", ["accept", "offered", "netinfo", "closed-after-station-loss"] + positive))
        self.assertTrue(complete_events("channel-loss", positive * 2))  # Real EOF.
        self.assertFalse(complete_events("channel-loss", ["accept", "offered", "netinfo", "closed-after-station-loss",
                                                          "accept", "offered"]))

    def test_channel_metrics_name_first_missing_step(self):
        ev = [("tcp_us", 1), ("tls_us", 2), ("certs_verified", 1), ("CHANNEL_AUTHENTICATED", 3),
              ("channel_loss_requested", 1), ("station_loss_observed", 1), ("station_reconnected", 1),
              ("tcp_us", 4), ("tls_us", 5)]
        peer = ["accept", "offered", "netinfo", "closed-after-station-loss", "accept"]
        m = ic.channel_metrics(ev, peer)
        self.assertIsNone(m["legs"][0]["first_missing_step"])
        self.assertEqual(m["legs"][1]["first_missing_step"], "VERSIONS/certificates offered by peer")
        self.assertEqual(m["loss"]["independent_departure"], "UNAVAILABLE")
        self.assertEqual(m["loss"]["first_leg_release"], "closed-after-station-loss")

    def test_verdicts(self):
        self.assertEqual(ic.verdict("held", True, True, ("PASS", 0), [], True), "PASS")
        self.assertEqual(ic.verdict("held", False, False, ("FAIL", 66), [], False), "FAIL")
        self.assertEqual(ic.verdict("held", True, True, None, [], True), "INCONCLUSIVE")
        self.assertEqual(ic.verdict("linger", False, False, ("FAIL", 66), [("stress_ready_rc", 1)], False),
                         "NOT_STIMULATED")
        self.assertEqual(ic.verdict("linger", True, True, ("PASS", 0), [("stress_wait_enter", 1)], True), "PASS")


if __name__ == "__main__":
    unittest.main()
