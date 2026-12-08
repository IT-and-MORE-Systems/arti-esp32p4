"""Focused #066 host controls. No serial access."""
from pathlib import Path
import socket
import tempfile
import unittest
from contextlib import closing
import campaign

class Controls(unittest.TestCase):
    def test_single_use_order(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            campaign.init(root)
            with closing(campaign.database(root)) as db:
                cid, = db.execute("SELECT id FROM campaign").fetchone()
            for case, valid in (("rx-rust", False),("rx-c",True),("rx-c",False),
                                ("rx-rust",True),("rx-rust",False)):
                m = {"campaign":cid,"case":case}
                if valid:
                    campaign.reserve(root,m)
                else:
                    with self.assertRaises(ValueError):
                        campaign.reserve(root,m)
            with closing(campaign.database(root)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM cases").fetchone()[0],2)

    def test_listen_and_one_echo(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1",0))
            port = other.getsockname()[1]
            other.listen(1)
            with self.assertRaisesRegex(ValueError,"bind/listen"):
                campaign.ReadyPeer("127.0.0.1",port,lambda _:None)
        peer = campaign.ReadyPeer("127.0.0.1",port,lambda _:None)
        self.assertEqual([e[0] for e in peer.events],["ready"])
        with socket.create_connection(("127.0.0.1",port),timeout=2) as client:
            client.sendall(b"P")
            self.assertEqual(client.recv(1),b"P")
        peer.thread.join(3)
        self.assertEqual(peer.result["status"],"completed")
        self.assertEqual(len(peer.addresses),1)

    def test_wrong_profile(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            c, _ = campaign.artifacts(root,"rx-c")
            target = root/"matched/rx-rust"
            target.mkdir()
            (target/"arti_runtime_probe.bin").write_bytes((c/"arti_runtime_probe.bin").read_bytes())
            with self.assertRaisesRegex(ValueError,"differs"):
                campaign.artifacts(root,"rx-rust")

    def test_partial_rejection(self):
        r = campaign.observe.decode(b"SG64 0 14 95 0 1\nSG64 END 1 1\n","rx-rust")
        self.assertEqual((r["observation"],r["lost"]),("GAP",1))
        self.assertEqual(r["explicit_findings"][0]["stage"],"TCP checksum")

if __name__=="__main__":
    unittest.main()
