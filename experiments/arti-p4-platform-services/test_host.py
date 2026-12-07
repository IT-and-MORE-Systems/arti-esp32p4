"""Exercise the platform probe in an explicitly injected disposable Windows build."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tomllib

HERE = Path(__file__).resolve().parent

def run(args, **kw):
    subprocess.run(args, check=True, **kw)

def verdict(args, expected, marker):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if p.returncode != expected or marker not in p.stdout or (expected and "NORMAL_SUCCESS" in p.stdout):
        raise RuntimeError(f"{args[-1]} returned {p.returncode}\n{p.stdout}")
    if args[-1] in ["cached02", "cached04", "sqlite"] and "CACHES_PRIMED" not in p.stdout:
        raise ValueError("failure before priming")
    print(f"PASS {args[-1]} (exit {expected}, {marker})", flush=True)

def build(lab):
    run(["cargo", "build", "--locked", "--target", "x86_64-pc-windows-msvc", "--bin", "platform-host", "-p", "p4-runtime-probe",
         "--no-default-features", "--features", "platform-host"], cwd=lab)
    return Path(os.environ["CARGO_TARGET_DIR"]) / "x86_64-pc-windows-msvc/debug/platform-host.exe"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("disposable", type=Path)
    args = parser.parse_args()
    base, lab = args.prepared.resolve(), args.disposable.resolve()
    run([sys.executable, "-B", HERE/"prepare.py", base, "--verify-only"])
    lab.mkdir(parents=True, exist_ok=False)
    # Cargo can reuse an object from a newer negative-control source across copied trees.
    os.environ["CARGO_TARGET_DIR"] = str(lab / "host-target")
    for name in ["Cargo.toml", "Cargo.lock", "README.md"]:
        shutil.copy(base/name, lab/name)
    for name in ["crates", "p4-deps", "p4-runtime-probe", "p4-image", "examples", "maint"]:
        shutil.copytree(base/name, lab/name)
    health = lab/"health.exe"
    run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", HERE/"tests/health.c", "-o", health])
    declarations = lab / "core-contract"
    shutil.copytree(HERE / "contracts", declarations)
    for header in declarations.glob("*.h"):
        header.chmod(0o444)
    run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-c", declarations/"core_adapter.c", "-o", lab/"adapter.o"])
    for case in ["cold", "startup", "partial", "repetition", "proportion", "window"]:
        ok = case == "window"
        verdict([health, case], 0 if ok else 48, "NORMAL_SUCCESS" if ok else "FATAL_LATCHED_AND_CLEARED")
    # Compile the exact ESP-IDF crate backends in place of Windows only in this test workspace.
    lock = tomllib.loads((lab/"Cargo.lock").read_text())
    cache = Path(os.environ.get("CARGO_HOME", Path.home()/".cargo"))/"registry/cache"
    root = lab/"Cargo.toml"
    backends = []
    for version, module, check in [
        ("0.2.17", "src/lib.rs", 'else if #[cfg(target_os = "espidf")]'),
        ("0.4.3", "src/backends.rs", 'else if #[cfg(target_os = "espidf")]'),
    ]:
        name = f"getrandom-{version}"
        archive, = cache.glob(f"*/{name}.crate")
        record, = (r for r in lock["package"] if r["name"]=="getrandom" and r["version"]==version)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != record["checksum"]:
            raise ValueError("registry checksum")
        with tarfile.open(archive) as tar:
            tar.extractall(lab/"injected", filter="data")
        selector = lab/"injected"/name/module
        original = selector.read_text()
        assert original.count(check) == 1
        selector.write_text(original.replace(check, 'else if #[cfg(any(platform_host_entropy, target_os = "espidf"))]'))
        backends.append((selector, original))
        with root.open("a") as out:
            out.write(f'\ngetrandom{version[2]} = {{ package="getrandom", path="injected/{name}" }}\n')
    probe = lab/"p4-runtime-probe"
    shutil.copy(HERE/"tests/host.rs", probe/"tests/platform_host.rs")
    (probe/"build.rs").write_text('fn main() { cc::Build::new().file("../p4-image/main/entropy.c").flag("/std:c11").compile("platform_entropy"); }\n')
    with (probe/"Cargo.toml").open("a") as out:
        out.write('\n[build-dependencies]\ncc="=1.11.0"\n[[bin]]\nname="platform-host"\npath="tests/platform_host.rs"\n')
    run(["cargo", "tree", "--offline", "-p", "p4-runtime-probe", "--features", "platform-host", "-e", "normal"],cwd=lab,stdout=subprocess.DEVNULL)
    os.environ["CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS"] = "--cfg platform_host_entropy"
    exe = build(lab)
    verdict([exe, "positive"], 0, "NORMAL_SUCCESS")
    for mode in ["cached02", "cached04", "sqlite"]:
        verdict([exe, mode], 48, "DETECTED_FATAL")
    # Restore a real native OS backend. Its bypass must evade the injected fault
    # and thus fail the original fatal verdict after both caches are primed.
    for (selector, original), mode in zip(backends, ["cached02","cached04"]):
        routed = selector.read_text()
        selector.write_text(original)
        verdict([build(lab), mode], 0, "NORMAL_SUCCESS")
        print(f"PASS restored OS backend rejected by {mode} fatal oracle", flush=True)
        selector.write_text(routed)
    sqlite_source = lab/"p4-deps/libsqlite3-sys-0.39.1/sqlite3/memory_vfs.c"
    routed = sqlite_source.read_text()
    needle = "#ifdef PLATFORM_SERVICES\n    platform_entropy_fill"
    assert routed.count(needle) == 1
    sqlite_source.write_text(routed.replace(needle, "#if 0\n    platform_entropy_fill"))
    verdict([build(lab), "sqlite"], 0, "NORMAL_SUCCESS")
    print("PASS restored SQLite OS randomness rejected by fatal oracle", flush=True)
    sqlite_source.write_text(routed)
    # Restore the old VFS wall clock and then the old runtime clock separately.
    for rel, needle, replacement, message in [
        ("p4-deps/libsqlite3-sys-0.39.1/sqlite3/memory_vfs.c",
         "#ifdef PLATFORM_SERVICES\n    return platform_julian_ms", "#if 0\n    return platform_julian_ms", "cold SQLite UTC"),
        ("crates/tor-rtcompat/src/tokio/offline.rs", "return owner.snapshot().utc.expect(\"admitted clock retains its estimate\");",
         "return SystemTime::now();", "validity interval"),
        ("crates/tor-rtcompat/src/tokio/offline.rs", "self.owner.validate(self.generation)?;", "", "clock or deadline"),
    ]:
        path=lab/rel
        text=path.read_text()
        assert text.count(needle)==1
        path.write_text(text.replace(needle,replacement))
        run_result=subprocess.run([build(lab),"positive"],capture_output=True,text=True)
        if run_result.returncode==0 or message not in run_result.stderr:
            raise ValueError(f"undetected substitution: {message} {run_result.stderr}")
        print(f"PASS rejected restored behavior: {message}",flush=True)
        path.write_text(text)

if __name__ == "__main__":
    main()
