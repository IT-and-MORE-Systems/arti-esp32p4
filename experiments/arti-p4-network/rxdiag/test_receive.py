"""Linux host regression for the real C echo probe and receive observer."""
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from observe import decode
from peer import serve

HERE=Path(__file__).resolve().parent

class Receive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.exe=Path(cls.tmp.name)/"probe"
        subprocess.run(["cc","-Wall","-Werror","-DRX64_TEST","-DSG68_MODE=1","-o",cls.exe,
                        *[HERE/n for n in ("rxdiag.c","echo.c","host_test.c")]],check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_parser_overflow(self):
        raw=subprocess.check_output([self.exe])
        self.assertIn(b" 26 ",raw)
        self.assertTrue(any(l.split()[4:]==[b"-1",b"-1"] for l in raw.splitlines() if b" 26 " in l))
        d=decode(raw,"rx-c")
        self.assertEqual(d["recorded"],192)
        self.assertGreater(d["lost"],0)
        self.assertEqual(d["observation"],"GAP")

    def exchange(self,behavior,expected):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0));listener.listen(1);listener.settimeout(8)
            errors=[]
            def run():
                try:
                    if behavior=="peer":
                        serve(listener,lambda addr:self.assertTrue(addr.is_loopback))
                    else:
                        with listener.accept()[0] as c:
                            c.settimeout(5);self.assertEqual(c.recv(1),b"P")
                            if behavior=="late":time.sleep(4.3)
                            c.sendall(b"P" if behavior=="late" else b"Q")
                except BaseException as e:errors.append(e)
            t=threading.Thread(target=run);t.start()
            try:r=subprocess.run([self.exe,str(listener.getsockname()[1])],capture_output=True,timeout=7)
            finally:t.join(7)
            self.assertFalse(t.is_alive());self.assertEqual(errors,[])
            self.assertEqual(r.returncode,expected)
            self.assertIn(b"SG64 END",r.stdout)
    def test_c_echo(self):self.exchange("peer",0)
    def test_wrong_byte(self):self.exchange("wrong",73)
    def test_late_byte(self):self.exchange("late",72)

    def test_evidence_gaps(self):
        stages=[(1,0,0),(2,0,0),(26,1,1),(25,0,1),(4,0,1),(27,1,1),(10,1,1),(11,1,1),
                (12,0,1),(6,0,1),(13,21,1),(14,1,1),(15,20,1),(16,4,1),(17,1,5760),
                (18,1,1),(19,1,0),(20,1,0),(21,1,0),(22,0,0)]
        def stream(events):
            lines=[f"SG64 {i} {s} {i} {a} {b}" for i,(s,a,b) in enumerate(events)]
            return ("\n".join(lines+[f"SG64 END {len(lines)} 0"])).encode()
        self.assertEqual(decode(stream(stages),"rx-rust")["observation"],"COMPLETE")
        for idx in range(len(stages)):
            self.assertEqual(decode(stream(stages[:idx]+stages[idx+1:]),"rx-rust")["observation"],"GAP")
        for stage in (4,6,11,12,14,16,17):
            rejected=[(s,-1 if s==stage else a,b) for s,a,b in stages]
            self.assertEqual(decode(stream(rejected),"rx-rust")["observation"],"GAP")
        wrong=stages[:];wrong[-3],wrong[-2]=wrong[-2],wrong[-3]
        self.assertEqual(decode(stream(wrong),"rx-rust")["observation"],"GAP")
        bad=[(s,0 if s==14 else a,b) for s,a,b in stages]
        self.assertEqual(decode(stream(bad),"rx-rust")["explicit_findings"][0]["stage"],"TCP checksum")
        self.assertEqual(decode(stream(stages).split(b"SG64 END")[0],"rx-rust")["observation"],"GAP")

if __name__=="__main__":unittest.main()
