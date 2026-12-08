"""Synthetic UART controls for the future runner. No board or connection."""
import json
import unittest

from ps_telemetry import interpret


ELF = "ab" * 32
OTHER = "cd" * 32


def boot(elf=ELF, experiment="052"):
    return b"SG27 " + json.dumps({"event":"boot","experiment":experiment,"board":"waveshare-p4-poe",
                                  "profile":"x","elf_sha256":elf},separators=(",",":")).encode()


def device(rc, status=None, alloc=0):
    status = status or ("PASS" if rc == 0 and alloc == 0 else "FAIL")
    return b'SG27 {"event":"result","status":"%s","rc":%d,"alloc_fail":%d}' % (status.encode(), rc, alloc)


def storage(calls=0):
    return b'SG27 {"event":"storage_calls","value":%d}' % calls


def transcript(events, sg64=b"", head=None, rc=None):
    lines = [boot()] if head is None else list(head)
    for name, value in events:
        if name == "exchange_rc" and sg64:
            lines.append(sg64)
        lines.append(b"SG27 " + json.dumps({"event":"rx68_" + name,"value":value},
                                           separators=(",",":")).encode())
    if rc is not None:
        lines += [storage(), device(rc)]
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
                    raw = transcript(probe_events(mode,exchange,probe),summary(probe),rc=probe)
                    r = interpret(raw,profile,ELF)
                    self.assertEqual(r["issues"],[])
                    self.assertEqual(r["image"],"VERIFIED")
                    self.assertTrue(r["attempted"])
                    self.assertEqual((r["exchange"],r["retirement"],r["restoration"],
                                      r["expected_controller_rc"]), (echo,retire,"VERIFIED",probe))
                    self.assertEqual(r["sg64"]["observation"],"GAP")
                    self.assertEqual((r["terminal"],r["device"]["rc"]),("MATCH",probe))

    def test_refusals(self):
        base = [("requested",0),("initial_rc",0),("initial_mode",1)]
        restore = [("restore_set_rc",0),("restore_get_rc",0),("restore_mode",1),("restore",1)]
        for events, rc in (([("requested",0),("initial_rc",-1),("restore",0)],75),
                           (base[:2]+[("initial_mode",2),("restore",0)],75),
                           (base+[("set_rc",-1)]+restore,76),
                           (base+[("set_rc",0),("check_rc",-1)]+restore,76),
                           (base+[("set_rc",0),("check_rc",0),("check_mode",1)]+restore,76)):
            r = interpret(transcript(events,rc=rc),"ps-none",ELF)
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
            result = interpret(transcript(events,summary(probe),rc=rc),"ps-min",ELF)
            self.assertEqual(result["issues"],[])
            self.assertEqual((result["exchange"],result["restoration"],
                              result["expected_controller_rc"]),("PASS","UNVERIFIED",rc))

    def test_gaps_duplicates_order_and_contradictions(self):
        good = probe_events(0)
        for i in range(len(good)):
            for altered in (good[:i]+good[i+1:], good[:i+1]+good[i:]):
                self.assertTrue(interpret(transcript(altered,summary(0)),"ps-none",ELF)["issues"])
        wrong_order = good[:]
        wrong_order[1:3] = reversed(wrong_order[1:3])
        self.assertTrue(interpret(transcript(wrong_order,summary(0)),"ps-none",ELF)["issues"])
        raw = transcript(good,summary(0),rc=0)
        self.assertEqual(interpret(raw,"ps-none",ELF)["issues"],[])
        self.assertTrue(interpret(raw,"ps-min",ELF)["issues"])
        for src, dst in ((b'probe_rc","value":0',b'probe_rc","value":72'),
                         (b'retired","value":1',b'retired","value":0'),
                         (b'restore","value":1',b'restore","value":2'),
                         (b'SG64 0 22 1 0 0',b'SG64 0 22 1 65 0')):
            self.assertTrue(interpret(raw.replace(src,dst),"ps-none",ELF)["issues"])
        r = interpret(transcript(good,rc=0),"ps-none",ELF)
        self.assertIn("missing SG64 transcript",r["issues"])
        self.assertEqual(r["exchange"],"PASS")

    def test_image_identity(self):
        events, sg = probe_events(1), summary(0)
        filtered = b'{"boot_elf": "%s", "revision": 1}' % ELF.encode()  # Runner's stored form.
        r = interpret(transcript(events,sg,[filtered],rc=0),"ps-min",ELF)
        self.assertEqual((r["image"],r["issues"]),("VERIFIED",[]))
        r = interpret(transcript(events,sg,[filtered.replace(ELF.encode(),OTHER.encode())],rc=0),"ps-min",ELF)
        self.assertIn("unexpected boot identity",r["issues"])
        for head, issue in (([], "missing boot identity"),
                            ([boot(),boot()], "duplicate boot identity"),
                            ([boot(OTHER)], "unexpected boot identity"),
                            ([boot(experiment="049")], "unexpected boot identity")):
            r = interpret(transcript(events,sg,head),"ps-min",ELF)
            self.assertIn(issue,r["issues"])
            self.assertEqual(r["image"],"UNVERIFIED")
            self.assertEqual(r["exchange"],"PASS")  # Other evidence stays separately visible.
        lines = transcript(events,sg,[]).split(b"\n")
        late = b"\n".join([lines[0],boot(),*lines[1:]])  # Boot after the first policy event.
        self.assertIn("boot identity after policy events",interpret(late,"ps-min",ELF)["issues"])
        with self.assertRaises(ValueError):
            interpret(transcript(events,sg),"ps-min",None)


class DeviceTerminal(unittest.TestCase):
    def test_terminal_result_binding(self):
        events, sg = probe_events(0), summary(0)
        good = transcript(events,sg,rc=0)
        self.assertEqual(interpret(good,"ps-none",ELF)["terminal"],"MATCH")
        filtered = good.replace(device(0),b'{"event": "result", "status": "PASS", "rc": 0, "alloc_fail": 0}')
        self.assertEqual(interpret(filtered,"ps-none",ELF)["issues"],[])
        deadline = b'{"event": "result", "status": "FAIL", "reason": "deadline", "rc": null}'
        for raw, issue in ((transcript(events,sg),"missing device result"),
                           (good+b"\n"+device(0),"duplicate device result"),
                           (good.replace(device(0),device(72)),"device result disagrees with controller"),
                           (good.replace(device(0),device(70,"PASS")),"contradictory device status"),
                           (good.replace(device(0),deadline),"device deadline or invalid terminal record")):
            with self.subTest(issue=issue):
                r = interpret(raw,"ps-none",ELF)
                self.assertIn(issue,r["issues"])
                self.assertNotEqual(r["terminal"],"MATCH")
                self.assertEqual(r["exchange"],"PASS")  # Other verdicts stay visible.
        lines = good.split(b"\n")
        early = b"\n".join(lines[:-3]+[lines[-2],lines[-1],lines[-3]])  # Before the final policy event.
        r = interpret(early,"ps-none",ELF)
        self.assertIn("device result before the last policy event",r["issues"])
        self.assertEqual(r["terminal"],"MISMATCH")

    def test_firmware_status_contract(self):
        """PASS exactly when rc, alloc_fail and storage_calls are all zero (main.c)."""
        events, sg = probe_events(0), summary(0)
        good = transcript(events,sg,rc=0)
        normalized = lambda status, rc, alloc=0: (
            b'{"event": "result", "status": "%s", "rc": %d, "alloc_fail": %d}' % (status.encode(), rc, alloc))
        for record, issue in ((device(0,"FAIL"),"contradictory device status"),
                              (normalized("FAIL",0),"contradictory device status"),
                              (device(0,"OK"),"device deadline or invalid terminal record"),
                              (normalized("OK",0),"device deadline or invalid terminal record"),
                              (device(0,"PASS",1),"contradictory device status"),
                              (b'SG27 {"event":"result","status":"PASS","rc":0}',
                               "device deadline or invalid terminal record")):
            with self.subTest(record=record):
                r = interpret(good.replace(device(0),record),"ps-none",ELF)
                self.assertIn(issue,r["issues"])
                self.assertEqual(r["terminal"],"MISMATCH")
        # Contract-consistent device failures bind, but never without an issue.
        for raw in (good.replace(device(0),device(0,"FAIL",1)),
                    good.replace(storage(),storage(1)).replace(device(0),device(0,"FAIL"))):
            r = interpret(raw,"ps-none",ELF)
            self.assertEqual(r["terminal"],"MATCH")
            self.assertEqual(r["issues"],["device allocation failure or protected storage call"])
        for raw, issue in ((good.replace(storage()+b"\n",b""),"missing, duplicate or late protected storage count"),
                           (good.replace(storage(),storage()+b"\n"+storage()),
                            "missing, duplicate or late protected storage count"),
                           (good.replace(storage()+b"\n",b"")+b"\n"+storage(),
                            "missing, duplicate or late protected storage count")):
            r = interpret(raw,"ps-none",ELF)
            self.assertIn(issue,r["issues"])
            self.assertEqual(r["terminal"],"MISMATCH")
        # A valid negative outcome keeps binding: FAIL/72 from a failed exchange.
        failed = transcript(probe_events(1,72,72),summary(72),rc=72)
        r = interpret(failed,"ps-min",ELF)
        self.assertEqual((r["issues"],r["terminal"],r["device"]["status"],r["exchange"]),
                         ([],"MATCH","FAIL","FAIL"))
        filtered = failed.replace(device(72),normalized("FAIL",72))
        self.assertEqual(interpret(filtered,"ps-min",ELF)["issues"],[])

    def test_matching_terminal_with_other_issue(self):
        """A matching terminal does not hide an explicit telemetry issue."""
        raw = transcript(probe_events(0),summary(0),rc=0).replace(b"SG64 0 22 1 0 0",b"SG64 0 22 1 72 0")
        r = interpret(raw,"ps-none",ELF)
        self.assertEqual(r["terminal"],"MATCH")
        self.assertEqual(r["issues"],["missing, duplicate or contradictory SG64 RX_RESULT"])

    def test_quarantine_and_refusal_results(self):
        quarantine = transcript(probe_events(1,0,65),summary(65),rc=65)
        r = interpret(quarantine,"ps-min",ELF)
        self.assertEqual((r["issues"],r["terminal"],r["retirement"]),([],"MATCH","UNRESOLVED"))
        refused = transcript([("requested",1),("initial_rc",0),("initial_mode",0),("restore",0)],rc=75)
        r = interpret(refused,"ps-min",ELF)
        self.assertEqual((r["issues"],r["terminal"],r["attempted"]),([],"MATCH",False))


if __name__ == "__main__":
    unittest.main()
