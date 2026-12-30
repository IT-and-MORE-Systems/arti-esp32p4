"""#181: the fuzz targets of fuzz/, in the rebuilt Arti tree.

  python ci/fuzz.py build TREE [--cov]                       (CARGO_TARGET_DIR says where; clang and the pinned nightly are needed)
  python ci/fuzz.py run TREE --seconds N [--only NAME ...] [--work DIR] [--keep DIR] [--jobs N]
  python ci/fuzz.py report TREE --work DIR                   (after build --cov: which code the corpus in DIR reaches)
  python ci/fuzz.py pack --work DIR                          (the smallest corpus with the same coverage becomes fuzz/corpus.zip)

A run starts from the saved corpus (fuzz/corpus.zip) and from seeds made here. If a target fails, its name is printed and nothing else: neither
the input nor what it did. With --keep (on a developer's machine) both are written there."""
import argparse
import concurrent.futures
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FUZZ = Path(os.environ.get("FUZZ_DIR", REPO / "fuzz"))
TRIPLE = "x86_64-unknown-linux-gnu"
CRATE = "fuzz181"
COVER = {"zstd": ["tor-dirclient/src/lab_zstd.rs"], "clock": ["p4-tor/src/clock.rs"]}
SAN = ["-Zsanitizer=address", "-Cpasses=sancov-module"] + ["-Cllvm-args=-sanitizer-coverage-" + x for x in ("level=4", "inline-8bit-counters", "pc-table", "trace-compares")]
CSAN = "-fsanitize=address -fsanitize-coverage=inline-8bit-counters,pc-table,trace-cmp -g1 -DZSTD_DISABLE_ASM"


def targets():
    return [b["name"] for b in tomllib.loads((FUZZ / "Cargo.toml").read_text())["bin"]]


def folder(cov=False):
    return Path(os.environ["CARGO_TARGET_DIR"]) / ("cov" if cov else "fuzz")


def build(a):
    crate = Path(a.tree).resolve() / CRATE
    shutil.copytree(FUZZ, crate, dirs_exist_ok=True)
    env = dict(os.environ, CC="clang", CXX="clang++", CARGO_INCREMENTAL="0", CARGO_TARGET_DIR=str(folder(a.cov)), RUSTFLAGS="-Awarnings --cfg fuzzing " + ("-Cinstrument-coverage" if a.cov else " ".join(SAN)))
    if not a.cov:
        env["CFLAGS_" + TRIPLE.replace("-", "_")] = CSAN
    return subprocess.run(["cargo", "build", "--release", "--bins", "--target", TRIPLE, *([] if a.unlocked else ["--locked"])], cwd=crate, env=env).returncode


def seeds(name, to):
    """Made-up inputs: the targets build valid frames, texts and orders of events from numbers, so numbers are what a seed is."""
    r = random.Random("181 " + name)
    for i in range(400):
        n = r.choice((6, 20, 60, 200, 700))
        b = bytes(r.choice((r.randrange(256), r.randrange(8), 0)) for _ in range(n))
        (to / f"seed{i}").write_bytes(bytes([i % 256]) + b)


def one(a, name, work, tmp):
    corpus = work / name
    corpus.mkdir(parents=True, exist_ok=True)
    if not any(corpus.iterdir()):
        saved = FUZZ / "corpus.zip"
        if saved.exists():
            with zipfile.ZipFile(saved) as z:
                for f in z.namelist():
                    if f.startswith(name + "/"):
                        (corpus / Path(f).name).write_bytes(z.read(f))
        seeds(name, corpus)
    art = tmp / name
    art.mkdir()
    # -timeout: an endless loop; -rss_limit_mb and -malloc_limit_mb: the process as a whole (each target has closer limits of its own).
    args = [str(folder() / TRIPLE / "release" / name), str(corpus), f"-max_total_time={a.seconds}", "-timeout=20", "-rss_limit_mb=2560", "-malloc_limit_mb=256", "-max_len=4096", "-print_final_stats=1", f"-artifact_prefix={art}/"]
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0:allocator_may_return_null=1", TMPDIR=str(art))
    try:
        r = subprocess.run(args, env=env, capture_output=True, text=True, errors="replace", timeout=a.seconds + 900)
        rc, out = r.returncode, r.stderr
    except subprocess.TimeoutExpired:
        rc, out = 1, "no end"
    runs = re.search(r"stat::number_of_executed_units:\s*(\d+)", out)
    cov = re.findall(r"cov: (\d+) ft: (\d+) corp: (\d+)", out)
    if rc and a.keep:
        to = Path(a.keep) / name
        to.mkdir(parents=True, exist_ok=True)
        (to / "output.txt").write_text(out[-60000:], encoding="utf-8")
        for f in art.iterdir():
            if f.is_file():
                shutil.copy(f, to)
    return name, rc, int(runs[1]) if runs else 0, cov[-1] if cov else ("0", "0", "0"), cov[0][0] if cov else "0"


def run(a):
    work = Path(a.work or tempfile.mkdtemp())
    rows, bad = [], []
    with tempfile.TemporaryDirectory() as tmp, concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
        for f in concurrent.futures.as_completed([pool.submit(one, a, n, work, Path(tmp)) for n in a.only or targets()]):
            name, rc, runs, cov, first = f.result()
            # A target that never gets past its first check does not count: more than one point beyond the first input.
            stuck = not rc and int(cov[0]) <= int(first) + 20 and int(cov[2]) < 20
            rows.append(f"| {name} | {runs} | {cov[0]} | {cov[1]} | {cov[2]} | {'**failed**' if rc else 'stuck' if stuck else 'ok'} |")
            bad += [name] if rc or stuck else []
            print(rows[-1], flush=True)
    text = "\n".join(["## Fuzz targets", "", "| Target | Executions | Code points reached | Features | Corpus | |", "| --- | --- | --- | --- | --- | --- |", *sorted(rows), ""])
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    for n in sorted(bad):
        print(f"FAIL target {n}")
    return 1 if bad else 0


def report(a):
    """Line coverage of the code each target is for, by its corpus."""
    tools = next(Path(subprocess.run(["rustc", "--print", "sysroot"], capture_output=True, text=True, check=True).stdout.strip()).glob("lib/rustlib/*/bin"))
    for n in a.only or targets():
        exe = folder(True) / TRIPLE / "release" / n
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, LLVM_PROFILE_FILE=f"{d}/%p-%m.profraw", TMPDIR=d)
            subprocess.run([str(exe), str(Path(a.work) / n), "-runs=0", "-timeout=60", "-rss_limit_mb=0"], env=env, capture_output=True)
            subprocess.run([str(tools / "llvm-profdata"), "merge", "-sparse", *map(str, Path(d).glob("*.profraw")), "-o", f"{d}/p"], check=True)
            j = json.loads(subprocess.run([str(tools / "llvm-cov"), "export", "-summary-only", f"-instr-profile={d}/p", str(exe)], capture_output=True, text=True, check=True).stdout)
        for f in j["data"][0]["files"]:
            if any(f["filename"].endswith(x) for x in (a.files or COVER.get(n, []))):
                s = f["summary"]
                print(f"| {n} | {'/'.join(f['filename'].split('/')[-3:])} | {s['lines']['covered']} of {s['lines']['count']} ({s['lines']['percent']:.0f} %) | {s['functions']['covered']} of {s['functions']['count']} |", flush=True)
    return 0


def pack(a):
    out = FUZZ / "corpus.zip"
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in targets():
            to = Path(d) / n
            to.mkdir()
            subprocess.run([str(folder() / TRIPLE / "release" / n), "-merge=1", "-timeout=20", "-rss_limit_mb=2560", str(to), str(Path(a.work) / n)], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", TMPDIR=d), capture_output=True, check=True)
            for f in sorted(to.iterdir()):
                z.writestr(zipfile.ZipInfo(f"{n}/{f.name[:16]}", (1980, 1, 1, 0, 0, 0)), f.read_bytes(), zipfile.ZIP_DEFLATED)
            print(n, len(list(to.iterdir())))
    print(out.stat().st_size, "B")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=("build", "run", "report", "pack"))
    p.add_argument("tree", nargs="?")
    p.add_argument("--cov", action="store_true")
    p.add_argument("--unlocked", action="store_true", help="after a change of fuzz/Cargo.toml")
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--only", nargs="*")
    p.add_argument("--files", nargs="*")
    p.add_argument("--work")
    p.add_argument("--keep")
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    return {"build": build, "run": run, "report": report, "pack": pack}[a.step](a)


if __name__ == "__main__":
    sys.exit(main())
