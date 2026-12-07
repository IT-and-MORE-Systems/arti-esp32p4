"""Synthetic UART controls for the future runner. No board or connection."""
import json
import unittest

from ps_telemetry import interpret


def transcript(events, sg64=b""):
    lines = []
    for name, value in events:
        if name == "exchange_rc" and sg64:
            lines.append(sg64)
        lines.append(b"SG27 " + json.dumps({"event":"rx68_" + name,"value":value},
                                           separators=(",",":")).encode())
    return b"\n".join(lines)


def probe_events(mode, exchange=0, probe=0):
    return [("requested",mode),("initial_rc",0),("initial_mode",1),
            ("set_rc",0),("check_rc",0),("check_mode",mode),
            ("exchange_rc",exchange),("probe_rc",probe),("retired",int(probe!=65)),
            ("restore_set_rc",0),("restore_get_rc",0),("restore_mode",1),("restore",1)]


def summary(rc):
    return f"SG64 0 22 1 {rc} 0\nSG64 END 1 0".encode()


class OrderedTelemetry(unittest.TestCase):
    def test_matched_profiles_and_quarantine(self):
        for profile, mode in (("ps-min",1),("ps-none",0)):
            for exchange, probe, echo, retire in ((0,0,"PASS","RESOLVED"),
                                                  (0,65,"PASS","UNRESOLVED"),
                                                  (72,65,"FAIL","UNRESOLVED"),
                                                  (-1,65,"UNKNOWN","UNRESOLVED"),
                                                  (-1,70,"UNKNOWN","RESOLVED")):
                with self.subTest(profile=profile, exchange=exchange, probe=probe):
                    raw = transcript(probe_events(mode,exchange,probe),summary(probe))
                    r = interpret(raw,profile)
                    self.assertEqual(r["issues"],[])
                    self.assertTrue(r["attempted"])
                    self.assertEqual((r["exchange"],r["retirement"],r["restoration"],
                                      r["expected_controller_rc"]), (echo,retire,"VERIFIED",probe))
                    self.assertEqual(r["sg64"]["observation"],"GAP")

    def test_refusals(self):
        base = [("requested",0),("initial_rc",0),("initial_mode",1)]
        restore = [("restore_set_rc",0),("restore_get_rc",0),("restore_mode",1),("restore",1)]
        for events, rc in (([("requested",0),("initial_rc",-1),("restore",0)],75),
                           (base[:2]+[("initial_mode",2),("restore",0)],75),
                           (base+[("set_rc",-1)]+restore,76),
                           (base+[("set_rc",0),("check_rc",-1)]+restore,76),
                           (base+[("set_rc",0),("check_rc",0),("check_mode",1)]+restore,76)):
            r = interpret(transcript(events),"ps-none")
            self.assertEqual(r["issues"],[])
            self.assertFalse(r["attempted"])
            self.assertEqual(r["expected_controller_rc"],rc)
            self.assertEqual(r["setup"],"REFUSED")
            self.assertIsNone(r["sg64"])

    def test_failed_restore_set_with_matching_readback(self):
        for probe, rc in ((0,77),(65,65)):
            events = probe_events(1,0,probe)
            events[-4] = ("restore_set_rc",-1)
            events[-1] = ("restore",2)
            result = interpret(transcript(events,summary(probe)),"ps-min")
            self.assertEqual(result["issues"],[])
            self.assertEqual((result["exchange"],result["restoration"],
                              result["expected_controller_rc"]),("PASS","UNVERIFIED",rc))

    def test_gaps_duplicates_order_and_contradictions(self):
        good = probe_events(0)
        for i in range(len(good)):
            for altered in (good[:i]+good[i+1:], good[:i+1]+good[i:]):
                self.assertTrue(interpret(transcript(altered,summary(0)),"ps-none")["issues"])
        wrong_order = good[:]
        wrong_order[1:3] = reversed(wrong_order[1:3])
        self.assertTrue(interpret(transcript(wrong_order,summary(0)),"ps-none")["issues"])
        raw = transcript(good,summary(0))
        self.assertTrue(interpret(raw,"ps-min")["issues"])
        for src, dst in ((b'probe_rc","value":0',b'probe_rc","value":72'),
                         (b'retired","value":1',b'retired","value":0'),
                         (b'restore","value":1',b'restore","value":2'),
                         (b'SG64 0 22 1 0 0',b'SG64 0 22 1 65 0')):
            self.assertTrue(interpret(raw.replace(src,dst),"ps-none")["issues"])
        r = interpret(transcript(good),"ps-none")
        self.assertIn("missing SG64 transcript",r["issues"])
        self.assertEqual(r["exchange"],"PASS")

if __name__ == "__main__":
    unittest.main()
