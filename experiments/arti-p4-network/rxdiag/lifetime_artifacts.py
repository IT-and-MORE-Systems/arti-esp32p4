"""Audit corrected RPC objects and compare all allocated sections of the two P4 ELFs."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from elftools.elf.elffile import ELFFile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def member(archive, name):
    """Extract one archive member in binary form. On Windows `ar p` writes
    stdout in text mode and rewrites line feeds."""
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["riscv32-esp-elf-ar","x",str(archive),name],cwd=work,check=True)
        return (Path(work)/name).read_bytes()


def read(path):
    return json.loads(path.read_bytes())


def elf_sections(data):
    image = ELFFile(io.BytesIO(data))
    return {s.name: (s["sh_addr"], s["sh_size"], b"" if s["sh_type"] == "SHT_NOBITS" else s.data())
            for s in image.iter_sections() if s["sh_flags"] & 2}


def compare(pair):
    left, right = pair
    if left.keys() != right.keys():
        raise ValueError("load section sets differ")
    sections = {}
    for name in left:
        addr, size, data = left[name]
        other_addr, other_size, other = right[name]
        if (addr,size) != (other_addr,other_size):
            raise ValueError("load layout differs: " + name)
        offsets = [i for i,(a,b) in enumerate(zip(data,other,strict=True)) if a!=b]
        sections[name] = dict(address=addr,bytes=size,changed_offsets=offsets)
    return sections


def inspect(lab, output, previous):
    meta = read(output/"artifacts.json")
    old_meta = read(previous/"artifacts.json")
    old_archive = (previous/"targets.zip").read_bytes()
    if digest(old_archive) != old_meta["archive_sha256"]:
        raise ValueError("historical comparison archive mismatch")
    here = Path(__file__).resolve().parent
    pins = read(here/"rpc-pins.json")
    for filename, expected in pins["output"].items():
        if digest((lab/"p4-image/main/rx70"/filename).read_bytes())!=expected:
            raise ValueError("isolated dependency changed: "+filename)
    new_elfs = []
    profiles = {}
    with zipfile.ZipFile(io.BytesIO(old_archive)) as old:
        for name, info in meta["profiles"].items():
            build = lab/("idf-"+name)
            targets = read(build/"compile_commands.json")
            copies = {p.name:p for p in (lab/"p4-image/main/rx70").rglob("*.c")}
            if not copies:
                raise ValueError("no isolated RPC implementation")
            linkmap = (build/"arti_runtime_probe.map").read_text(encoding="utf-8")
            binary = (build/"arti_runtime_probe.elf").read_bytes()
            symbols = ELFFile(io.BytesIO(binary)).get_section_by_name(".symtab")
            linked = {sym.name:sym["st_value"] for sym in symbols.iter_symbols()
                      if sym["st_shndx"] != "SHN_UNDEF"}
            objects = {}
            for file, path in copies.items():
                rows = [r for r in targets if Path(r["file"]).name==file]
                if len(rows)!=1 or Path(rows[0]["file"]).resolve()!=path.resolve():
                    raise ValueError("incorrect compile source: "+file)
                obj = build/rows[0]["output"]
                archive = re.search(r"^([^\r\n(]+\.a)\("+re.escape(obj.name)+r"\)",linkmap,re.M)
                if not archive:
                    raise ValueError("missing linked object: "+file)
                raw = obj.read_bytes()
                if member(build/archive[1].strip(),obj.name) != raw:
                    raise ValueError("linked archive member differs: "+file)
                symtab = ELFFile(io.BytesIO(raw)).get_section_by_name(".symtab")
                exports = {sym.name:linked[sym.name] for sym in symtab.iter_symbols()
                           if sym["st_info"]["bind"]=="STB_GLOBAL" and sym["st_info"]["type"]=="STT_FUNC"
                           and sym["st_shndx"]!="SHN_UNDEF" and sym.name in linked}
                if not exports:
                    raise ValueError("no linked RPC function in "+file)
                objects[file] = dict(source_sha256=digest(path.read_bytes()),object_sha256=digest(raw),
                                     archive=archive[1].strip(),linked_exports=exports)
            if digest(binary) != info["linked"]["elf_sha256"]:
                raise ValueError("unmatched linked audit")
            section = elf_sections(binary)
            new_elfs.append(section)
            old_elf = old.read(name+"/arti_runtime_probe.elf")
            if digest(old_elf)!=old_meta["profiles"][name]["files"]["arti_runtime_probe.elf"]:
                raise ValueError("historical ELF mismatch")
            prior = elf_sections(old_elf)
            changes = {key:section[key][1]-prior[key][1] for key in section.keys() & prior.keys()
                       if section[key][1]!=prior[key][1]}
            profiles[name]=dict(objects=objects,section_size_changes_since_069=changes,
                                link_map_sha256=digest((build/"arti_runtime_probe.map").read_bytes()))
    result = dict(profiles=profiles,allocated_section_comparison=compare(new_elfs),
                  patch_sha256=digest((here/"hosted-lifetime.patch").read_bytes()),
                  pinned_source_sha256=pins)
    if {k:v["source_sha256"] for k,v in profiles["ps-min"]["objects"].items()} != {
            k:v["source_sha256"] for k,v in profiles["ps-none"]["objects"].items()}:
        raise ValueError("comparison sources differ")
    (output/"linked-rpc.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("lab","output","previous"):
        parser.add_argument(key,type=Path)
    args=parser.parse_args()
    inspect(args.lab,args.output,args.previous)
