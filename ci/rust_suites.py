"""#178: the host suites of docs/engineering/175-first-connection.md section 7, on the rebuilt tree.

  python ci/rust_suites.py TREE [--build-only | --run-only] [--only NAME ...]

The component's Rust files of this repository are copied over the tree's first, so that a change to them is what gets tested. Everything is
built before the first test runs; the stop tests run one by one, alone. No retry: a test that fails is reported by name."""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
P4 = "host-compact,arti-client/lab-obs,tor-rtcompat/lab-obs,tor-persist/lab-obs"
NETDIR = "hs-common hs-service testing"
SUITES = [  # name, cargo arguments, arguments to the test binaries
    ("dirmgr", ["-p", "tor-dirmgr", "--release", "--lib", "--features", "lab-private-cache,lab-compact-cache,static,rusqlite/bundled"], []),
    ("hsclient", ["-p", "tor-hsclient", "--all-features", "--lib"], []),
    ("netdir", ["-p", "tor-netdir", "--features", NETDIR, "--lib", "--test", "lab_live_145"], []),
    ("netdir-lab-obs", ["-p", "tor-netdir", "--features", NETDIR + " lab-obs", "--lib"], []),
    ("netdir-beside-stock", ["-p", "tor-netdir-sbs", "--release"], ["--test-threads=1"]),
    ("dirclient", ["-p", "tor-dirclient"], ["--test-threads=1"]),
    ("circmgr", ["-p", "tor-circmgr", "--lib", "--features", "hs-common hs-client hs-service vanguards testing"], []),
    ("guardmgr", ["-p", "tor-guardmgr", "--lib"], []),
    ("guardmgr-all", ["-p", "tor-guardmgr", "--lib", "--all-features"], []),
    ("guardmgr-commit", ["-p", "tor-guardmgr", "--lib", "--features", "commit-before-use vanguards"], []),
    ("guardmgr-full", ["-p", "tor-guardmgr", "--lib", "--features", "full durable-restart-test commit-before-use lab-obs"], []),
    ("persist", ["-p", "tor-persist", "--lib"], []),
    ("persist-durable", ["-p", "tor-persist", "--features", "testing state-dir lab-obs"], []),
    ("persist-all", ["-p", "tor-persist", "--all-features"], []),
    ("p4-network", ["-p", "p4-network"], ["--test-threads=1"]),
    ("p4-tor", ["-p", "p4-tor", "--release", "--features", P4, "--lib", "--tests"], ["--test-threads=1"]),
]
# Stop tests: left out of their suite and then run one by one. (suite, test)
ALONE = [
    ("dirmgr", "bootstrap::test::stop_ends_the_downloads_167"),
    ("netdir-lab-obs", "test::stop_ends_the_directory_170"),
    ("netdir-lab-obs", "test::stop_ends_the_import_167"),
    ("netdir-lab-obs", "test::stop_ends_the_pick_169"),
    ("circmgr", "mgr::test::no_circuit_begins_after_a_stop_170"),
    ("guardmgr-all", "daemon::test_169::no_update_starts_after_a_stop_169"),
    ("guardmgr-all", "test::a_stop_ends_the_filter_pass_170"),
    ("guardmgr-all", "test::no_guard_is_chosen_after_a_stop_170"),
]
# Not run here, by name: (suite, test name, why). A name that no test has is reported.
DATA = "needs the private copy of a real directory"
SKIP = [("netdir-beside-stock", t, DATA) for t in ("private_directory", "large_requests_and_old_save_133", "refresh_after_refresh_as_stock_175")]
SKIP += [("p4-tor", t, DATA) for t in ("old_slot_read_new_slot_32k_142", "consensus_and_diff_to_card_census_139", "consensus_zstd_census_139",
                                       "md_lzma_pieces_no_request_of_128k_139", "md_zstd_census_139")]
# These files are also modules of another test binary, so each name exists twice.
SKIP += [("p4-tor", p + t, DATA) for module, tests in (
    ("cold_122", "changed_byte_gets_the_ram_verdict cold_download_against_stock cut_body_leaves_no_file real_body_to_file_equals_ram"),
    ("md_123", "changed_between_write_and_read_refused cut_download_leaves_no_usable_entry real_mds_card_against_ram"),
    ("refresh_121", "refresh_through_the_card_against_stock"),
    ("stream_120", "streamed_consensus_signatures_and_mutations")) for t in tests.split() for p in ("", module + "::")]
SKIP += [("p4-tor", "census_load_without_compact_156", DATA + " (without it the test returns early and would count as passed)")]


def prepare(tree):
    for f in (REPO / "components" / "simplego_tor" / "rust").glob("*.rs"):
        shutil.copyfile(f, tree / "p4-tor" / "src" / "sgtor" / f.name)


def environment():
    env = dict(os.environ)
    env.update(CARGO_PROFILE_RELEASE_OPT_LEVEL="s", CARGO_PROFILE_DEV_DEBUG="false", CARGO_PROFILE_TEST_DEBUG="false", CARGO_INCREMENTAL="0",
               CARGO_TERM_COLOR="never", RUST_BACKTRACE="1",
               LIBSQLITE3_FLAGS="-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5",
               SG_BOARD_SMP=str(REPO / "components" / "simplego_tor" / "rust" / "board_smp.rs"),
               SG_DIR_117="/nonexistent/no-real-directory-data", SG_COLD_122="/nonexistent/no-real-cold-body")
    return env


def cargo(tree, args, env):
    """Runs cargo, echoing its output; returns (exit code, output)."""
    print("+ cargo " + " ".join(args), flush=True)
    p = subprocess.Popen(["cargo", *args], cwd=tree, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    out = []
    for line in p.stdout:
        sys.stdout.write(line)
        out.append(line)
    sys.stdout.flush()
    return p.wait(), "".join(out)


def counts(out):
    n = [0, 0, 0]
    for m in re.finditer(r"^test result: \S+ (\d+) passed; (\d+) failed; (\d+) ignored", out, re.M):
        n = [a + int(b) for a, b in zip(n, m.groups())]
    return n


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tree", type=Path)
    p.add_argument("--build-only", action="store_true")
    p.add_argument("--run-only", action="store_true")
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    tree, env = a.tree.resolve(), environment()
    prepare(tree)
    suites = [s for s in SUITES if not a.only or s[0] in a.only]
    if not a.run_only:
        broken = []
        for name, args, _ in suites:
            rc, _out = cargo(tree, ["test", "--locked", "--no-run", *args], env)
            if rc:
                broken.append(name)
        if broken:
            report([], [], [f"does not build: {', '.join(broken)}"])
            return 1
    if a.build_only:
        return 0
    rows, names, problems = [], [], []
    for name, args, bin_args in suites:
        left_out = [t for s, t in ALONE if s == name] + [t for s, t, _ in SKIP if s == name]
        extra = ["--exact", *[x for t in left_out for x in ("--skip", t)]] if left_out else []
        rc, out = cargo(tree, ["test", "--locked", "--no-fail-fast", *args, "--", *bin_args, *extra], env)
        ok, bad, ignored = counts(out)
        failed = sorted(set(re.findall(r"^test (\S+)(?: - should panic)? \.\.\. FAILED", out, re.M)))
        rows.append((name, ok, bad, ignored, len(left_out)))
        names += [(name, t) for t in failed]
        if rc and not failed:
            problems.append(f"{name}: cargo ended with {rc} and no failing test by name (a crash or a hang-up)")
        elif not ok and not bad:
            problems.append(f"{name}: no test ran")
    for name, test in ALONE:
        args = next((s[1] for s in suites if s[0] == name), None)
        if args is None:
            continue
        only_lib = [x for x in args if x not in ("--test", "lab_live_145")]
        rc, out = cargo(tree, ["test", "--locked", *only_lib, test, "--", "--exact", "--ignored", "--test-threads=1"], env)
        ok, bad, _ = counts(out)
        rows.append((f"alone: {test}", ok, bad, 0, 0))
        if rc or ok != 1:
            names.append((name, test))
    report(rows, names, problems)
    return 1 if names or problems or any(r[2] for r in rows) else 0


def report(rows, failed, problems):
    out = ["## Rust host suites", "", "| Suite | Passed | Failed | Ignored by the source | Left out of the pass |", "| --- | --- | --- | --- | --- |"]
    out += [f"| {n} | {a} | {b} | {c} | {d} |" for n, a, b, c, d in rows]
    out += ["", f"Passed in all: {sum(r[1] for r in rows)}.", "", "### Failed (no retry)", ""]
    out += [f"- {s}: `{t}`" for s, t in failed] + [f"- {x}" for x in problems] or ["- none"]
    out += ["", "### Skipped by name", ""]
    out += [f"- {s}: `{t}`: {why}" for s, t, why in SKIP] or ["- none"]
    text = "\n".join(out) + "\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)


if __name__ == "__main__":
    sys.exit(main())
