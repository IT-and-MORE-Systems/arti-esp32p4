"""Ephemeral loopback relay for the host channel adapter test."""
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

def create(path, tag="peer", stall=False, reconnect=False):
    identity = ed25519.Ed25519PrivateKey.generate()
    signing = ed25519.Ed25519PrivateKey.generate()
    legacy = rsa.generate_private_key(65537, 1024)
    ed = identity.public_key().public_bytes_raw()
    expires = int(time.time() // 3600) + 1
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
    def variable(kind, data):
        return struct.pack(">IBH",0,kind,len(data)) + data
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    (path / "cert.pem").write_text(ssl.DER_cert_to_PEM_cert(tls_der))
    context.load_cert_chain(path / "cert.pem", path / "private.pem")
    listener = socket.create_server(("127.0.0.1",0))
    listener.settimeout(45)
    port = listener.getsockname()[1]
    rsa_id = hashlib.sha1(legacy.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.PKCS1)).digest()
    (path / (tag + ".bin")).write_bytes(socket.inet_aton("127.0.0.1") + struct.pack(">H",port) + ed + rsa_id)
    errors = []
    def read_exact(conn, n):
        out = bytearray()
        while len(out) < n:
            block = conn.recv(n - len(out))
            if not block: raise ValueError("fixture EOF")
            out.extend(block)
        return out
    def serve():
        try:
            with listener:
                for leg in range(2 if reconnect else 1):
                    raw,_ = listener.accept()
                    with context.wrap_socket(raw, server_side=True) as conn:
                        conn.settimeout(10)
                        circ,cmd,n = struct.unpack(">HBH",read_exact(conn,5))
                        assert circ == 0 and cmd == 7 and 2 <= n <= 64
                        assert (5,) in struct.iter_unpack(">H",read_exact(conn,n))
                        if stall or (reconnect and leg == 0):
                            (path / (tag + ".ready")).touch()
                            while conn.recv(512):
                                pass
                            continue
                        netinfo = struct.pack(">I",int(time.time())) + b"\x04\x04\x7f\x00\x00\x01\x00"
                        conn.sendall(struct.pack(">HBHH",0,7,2,5) + variable(129,cert_cell)
                                     + variable(130, bytes(34)) + struct.pack(">IB",0,8) + netinfo.ljust(509,b"\0"))
                        assert read_exact(conn,514)[:5] == struct.pack(">IB",0,8)
                        # Keep the peer alive until the client terminates its reactor.
                        while conn.recv(512):
                            pass
        except Exception as exc:
            errors.append(type(exc).__name__)
    worker = threading.Thread(target=serve,daemon=True)
    worker.start()
    return worker, errors
