"""Fetch a microdesc consensus and a consensus diff in each encoding from one
directory authority (plain HTTP DirPort), for decoder memory measurement (#086 G2).
Usage: fetch.py OUTDIR AUTHORITY_HOST:PORT"""
import hashlib, http.client, json, re, sys, time, urllib.request
out, auth = sys.argv[1], sys.argv[2]
host, port = auth.rsplit(":", 1)
ENC = {"identity": "identity", "deflate": "deflate", "zstd": "x-zstd", "xz": "x-tor-lzma"}
def get(path, enc, extra=None):
    c = http.client.HTTPConnection(host, int(port), timeout=120)
    h = {"Accept-Encoding": enc}
    h.update(extra or {})
    c.request("GET", path, headers=h)
    r = c.getresponse()
    body = r.read()
    return r.status, r.getheader("Content-Encoding"), body
meta = {}
# The old base: a consensus from CollecTor, about three hours old.
idx = urllib.request.urlopen("https://collector.torproject.org/recent/relay-descriptors/microdescs/consensus-microdesc/", timeout=120).read().decode()
names = sorted(set(re.findall(r'href="(\d{4}-\d\d-\d\d-\d\d-00-00-consensus-microdesc)"', idx)))
base_name = names[-4]
base = urllib.request.urlopen("https://collector.torproject.org/recent/relay-descriptors/microdescs/consensus-microdesc/" + base_name, timeout=120).read()
base = base[base.index(b"network-status-version"):]
cut = base.index(b"\ndirectory-signature ") + len(b"\ndirectory-signature ")
digest = hashlib.sha3_256(base[:cut]).hexdigest().upper()
meta["base"] = {"name": base_name, "bytes": len(base)}
open(f"{out}/base.txt", "wb").write(base)
for kind in ("full", "diff"):
    for name, enc in ENC.items():
        extra = {"X-Or-Diff-From-Consensus": digest} if kind == "diff" else None
        st, ce, body = get("/tor/status-vote/current/consensus-microdesc", enc, extra)
        open(f"{out}/{kind}.{name}", "wb").write(body)
        meta[f"{kind}.{name}"] = {"status": st, "content_encoding": ce, "bytes": len(body),
                                  "is_diff": body[:40].startswith(b"network-status-diff-version") if name == "identity" else None}
        time.sleep(2)
json.dump(meta, open(f"{out}/meta.json", "w"), indent=1)
print(json.dumps(meta))
