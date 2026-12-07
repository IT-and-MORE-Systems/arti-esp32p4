"""Scan staged publication inputs against private campaign values and evidence types."""
import argparse
import base64
import io
import json
from pathlib import Path
import subprocess
import zipfile

def check(base, credentials, inventory, root):
    wifi = json.loads(credentials.read_bytes())
    needles = {v.encode() for v in (wifi["ssid"],wifi["password"]) if v}
    for key in ("host","board","station_mac","bssid","approved_lan","dhcp_server","gateway","ap_address","host_mac","ssid","interface_guid"):
        if value := inventory.get(key):
            needles.add(str(value).encode())
            if key.endswith("mac") or key == "bssid":
                needles.add(value.replace(":","-").encode())
    for path in [*root.glob("*/manifest.json"), *root.glob("hotspot/*/manifest.json")]:
        m = json.loads(path.read_bytes())
        if m.get("case") in ("rx-c","rx-rust") and m.get("campaign","").startswith("066-"):
            continue  # The one-shot echo fixture has no relay keys.
        for key in ("ed","rsa"):
            raw = bytes.fromhex(m[key])
            needles.update((raw,raw.hex().encode(),base64.b64encode(raw).rstrip(b"=")))
    for capture in root.glob("hotspot/*/hotspot.pcapng"):
        from hotspot_evidence import station_lease
        lease, _, _ = station_lease(capture.parent)
        for value in [*lease["observed_addresses"], lease["station_mac"], lease["bssid"], lease["dhcp_server"]]:
            needles.add(value.encode())
            needles.add(value.replace(":","-").encode())
    def scan(name, data):
        if (Path(name).suffix.lower() in (".pcap",".pcapng",".etl",".dpapi",".cap",".sqlite",".pem",".key",".private")
                or data[:4] in (b"\x0a\x0d\x0d\x0a", b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4")
                or data.startswith(b"SQLite format 3\0")):
            raise ValueError("private evidence type in publication")
        if any(v in data or v.upper() in data or v in name.encode() for v in needles):
            raise ValueError("private value in publication")
        if data.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for member in archive.namelist():
                    scan(member,archive.read(member))
    files = subprocess.check_output(["git","diff","--cached","--name-only","--diff-filter=ACMR","-z",base])
    names = [name.decode() for name in files.split(b"\0") if name]
    if not names:
        raise ValueError("empty staged publication")
    for name in names:
        scan(name,subprocess.check_output(["git","show",":"+name]))
    print("PASS private scan",len(names),"staged blobs, including archive members")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base")
    p.add_argument("credentials",type=Path)
    p.add_argument("inventory",type=Path)
    p.add_argument("root",type=Path)
    a = p.parse_args()
    check(a.base,a.credentials,json.loads(a.inventory.read_bytes()),a.root)
