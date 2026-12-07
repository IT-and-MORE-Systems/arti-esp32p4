"""Controlled Tor link peer. All identities and endpoint records are private."""
import ipaddress
import select
from datetime import datetime, timedelta, timezone
import hashlib
import socket
import ssl
import struct
import subprocess
import threading
import time
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa

def tls_material(path):
    subprocess.run(["openssl", "req", "-new", "-x509", "-newkey", "ec",
                    "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "1",
                    "-subj", "/CN=fixture.invalid", "-keyout", "private.pem",
                    "-outform", "DER", "-out", "cert.der"], cwd=path, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def certificates(path):
    identity = ed25519.Ed25519PrivateKey.generate()
    signing = ed25519.Ed25519PrivateKey.generate()
    legacy = rsa.generate_private_key(65537, 1024)
    ed = identity.public_key().public_bytes_raw()
    expires = int(time.time() // 3600) + 24
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "fixture.invalid")])
    now = datetime.now(timezone.utc)
    x509id = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
              .public_key(legacy.public_key()).serial_number(1).not_valid_before(now - timedelta(days=1))
              .not_valid_after(now + timedelta(days=1)).sign(legacy, hashes.SHA256()).public_bytes(ser.Encoding.DER))
    tls_der = (path / "cert.der").read_bytes()
    def ed_cert(kind, keytype, subject, signer):
        body = struct.pack(">BBIB", 1, kind, expires, keytype) + subject
        body += b"\x01\x00\x20\x04\x00" + signer.public_key().public_bytes_raw()
        return body + signer.sign(body)
    cross = ed + struct.pack(">I", expires)
    legacy_key = path / "legacy.pem"
    legacy_key.write_bytes(legacy.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
    sig = subprocess.check_output(["openssl","pkeyutl","-sign","-inkey",str(legacy_key)],
                                  input=hashlib.sha256(b"Tor TLS RSA/Ed25519 cross-certificate" + cross).digest())
    certs = [(2,x509id), (4,ed_cert(4,1,signing.public_key().public_bytes_raw(),identity)),
             (5,ed_cert(5,3,hashlib.sha256(tls_der).digest(),signing)), (7,cross + bytes([len(sig)]) + sig)]
    cert_cell = bytes([len(certs)]) + b"".join(struct.pack(">BH", k, len(v)) + v for k,v in certs)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    (path / "cert.pem").write_text(ssl.DER_cert_to_PEM_cert(tls_der))
    context.load_cert_chain(path / "cert.pem", path / "private.pem")
    rsa_id = hashlib.sha1(legacy.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.PKCS1)).digest()
    return context, cert_cell, ed + rsa_id


class Peer:
    def __init__(self, path, scenario="positive", *, bind="127.0.0.1", board="127.0.0.1",
                 tag="peer", duration=65, station_check=None, station_lost=None):
        if scenario not in ("positive", "identity", "cold", "pending-loss", "channel-loss",
                            "stalled-link", "held", "linger"):
            raise ValueError("unknown fixture scenario")
        self.scenario = scenario
        self.board = None if board is None and (scenario == "cold" or station_check) else ipaddress.IPv4Address(board)
        self.station_lost = station_lost
        self.station_check = station_check
        self.station_addresses = []
        addr = ipaddress.IPv4Address(bind)
        if addr.is_unspecified or not addr.is_private:
            raise ValueError("fixture needs a specific private interface")
        self.context, self.certs, ids = certificates(path)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if scenario == "linger":
                self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
            self.listener.bind((str(addr), 0))
            self.listener.listen(2)
            host, port = self.listener.getsockname()
            self.record = socket.inet_aton(host) + struct.pack(">H", port) + ids
            (path / (tag + ".bin")).write_bytes(self.record)
        except BaseException:
            self.listener.close()
            raise
        self.ready = path / (tag + ".ready")
        self.deadline = time.monotonic() + duration
        self.stop = threading.Event()
        self.started_ns = time.monotonic_ns()
        self.timings = []
        self.events = []
        self.errors = []
        self.worker = threading.Thread(target=self.serve)
        self.worker.start()

    def remaining(self, end):
        t = min(end, self.deadline) - time.monotonic()
        if t <= 0:
            raise TimeoutError("fixture deadline")
        return t

    def recv(self, conn, n, end):
        conn.settimeout(self.remaining(end))
        data = conn.recv(n)
        if not data:
            raise EOFError
        return data

    def exact(self, conn, n, end):
        out = bytearray()
        while len(out) < n:
            out.extend(self.recv(conn, n - len(out), end))
        return out

    def leg(self, conn, addr, index, accepted_at):
        end = min(self.deadline, time.monotonic() + 40)
        recv = lambda n: self.exact(conn, n, end)
        circ, cmd, size = struct.unpack(">HBH", recv(5))
        if (circ, cmd) != (0, 7) or not 2 <= size <= 64 or size % 2:
            raise ValueError("invalid VERSIONS")
        if (5,) not in struct.iter_unpack(">H", recv(size)):
            raise ValueError("no version 5")
        if self.scenario == "stalled-link" or self.scenario == "pending-loss" and index == 0:
            self.ready.touch()
            while self.recv(conn, 512, end):
                pass
        def variable(kind, data):
            return struct.pack(">IBH", 0, kind, len(data)) + data
        netinfo = struct.pack(">IBB", int(time.time()), 4, 4) + addr.packed + b"\0"
        conn.sendall(struct.pack(">HBHH", 0, 7, 2, 5) + variable(129, self.certs)
                     + variable(130, bytes(34)) + struct.pack(">IB", 0, 8) + netinfo.ljust(509,b"\0"))
        self.mark("link", "certificates-offered")
        self.events.append("offered")
        if self.scenario == "identity":
            self.recv(conn, 1, end)
            raise ValueError("client data after identity mismatch")
        client = recv(514)
        expected = struct.pack(">IBIBB", 0, 8, 0, 4, 4) + self.record[:4] + b"\0"
        if not client.startswith(expected):
            raise ValueError("expected client NETINFO")
        self.events.append("netinfo")
        if self.scenario == "channel-loss" and index == 0 and self.station_lost:
            # Wi-Fi loss may leave the server TCP socket open beyond backoff.
            # Only a confirmed station departure or a real EOF releases this leg.
            while self.remaining(end) > 0:
                if self.station_lost(accepted_at):
                    self.events.append("closed-after-station-loss")
                    return
                if conn.pending() or select.select([conn], [], [], min(.2,self.remaining(end)))[0]:
                    self.recv(conn, 512, end)
        while self.recv(conn, 512, end):
            pass

    def mark(self, role, phase):
        self.timings.append(dict(role=role, phase=phase,
                                 elapsed_us=(time.monotonic_ns()-self.started_ns)//1000))

    def echo(self, conn, byte, phase):
        conn.settimeout(min(10,self.remaining(self.deadline)))
        if conn.recv(1) != byte:
            raise ValueError("unexpected stress byte")
        self.mark("progress", phase + "-received")
        conn.sendall(byte)
        self.mark("progress", phase + "-sent")

    def serve(self):
        try:
            expected = 2 if self.scenario in ("held","linger","channel-loss","pending-loss") else 1
            index = 0
            held = progress = None
            while True:
                if self.stop.is_set() and not select.select([self.listener], [], [], 0)[0]:
                    break
                if not select.select([self.listener], [], [], min(.1, self.remaining(self.deadline)))[0]:
                    continue
                raw, remote = self.listener.accept()
                accepted_at = time.time()
                stress = self.scenario in ("held","linger")
                role = ("progress" if index == 0 else "stressed") if stress else "link"
                self.mark(role, "accept")
                with raw:
                    addr = ipaddress.IPv4Address(remote[0])
                    if self.scenario == "cold" or index >= expected:
                        raise ValueError("unexpected fixture connection")
                    if self.station_check:
                        self.station_check(addr)
                    elif addr != self.board:
                        raise ValueError("unexpected fixture connection")
                    self.mark(role, "validated")
                    self.station_addresses.append(str(addr))
                    self.events.append("accept")
                    raw.settimeout(min(10, self.remaining(self.deadline)))
                    if stress:
                        if index == 0:
                            self.echo(raw, b"P", "setup")
                            self.events.append("prepared")
                            progress = raw.dup()
                        else:
                            held = raw.dup()
                            self.echo(progress, b"M", "measured")
                            self.events.append("echo")
                    else:
                        start = len(self.events)
                        try:
                            with self.context.wrap_socket(raw, server_side=True) as conn:
                                self.mark(role, "tls-ready")
                                self.leg(conn, addr, index, accepted_at)
                        except (EOFError, BrokenPipeError, ConnectionResetError, ConnectionAbortedError, ssl.SSLEOFError):
                            leg = self.events[start:]
                            pending = self.scenario == "pending-loss" and index == 0
                            if not (pending or self.scenario == "stalled-link" or "netinfo" in leg
                                    or self.scenario == "identity" and "offered" in leg):
                                raise
                            self.events.append("closed")
                    index += 1
                if index == expected and self.board and self.board.is_loopback:
                    break
        except Exception as exc:
            self.errors.append(type(exc).__name__)
        finally:
            if progress is not None:
                progress.close()
            if held is not None:
                held.close()
            self.listener.close()

    def finish(self):
        self.stop.set()
        self.worker.join(42)
        if self.worker.is_alive() or self.errors:
            raise ValueError("fixture failed: " + ",".join(self.errors))
        if not complete_events(self.scenario, self.events):
            raise ValueError("incomplete peer observations")


def complete_events(scenario, events, refined=True):
    wanted = {
        "cold": [], "positive": ["accept","offered","netinfo","closed"],
        "identity": ["accept","offered","closed"], "stalled-link": ["accept","closed"],
        "held": ["accept","prepared","accept","echo"], "linger": ["accept","prepared","accept","echo"],
    }
    wanted["pending-loss"] = ["accept","closed"] + wanted["positive"]
    wanted["channel-loss"] = wanted["positive"] * 2
    if (scenario == "channel-loss" and events ==
            ["accept","offered","netinfo","closed-after-station-loss"] + wanted["positive"]):
        return True
    if not refined and scenario in ("held","linger"):
        return events == ["accept","accept","echo"]
    return events == wanted[scenario]


def create(path, tag="peer", stall=False, reconnect=False):
    """Compatibility entry point for the accepted Rust tests."""
    scenario = "stalled-link" if stall else "pending-loss" if reconnect else "positive"
    peer = Peer(path, scenario, tag=tag)
    return peer.worker, peer.errors
