"""Run the new caller regression against the reviewed outer function in a disposable lab."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REVIEW = "8b4eb82a8b6e6c7ac65be60301ffc5724ba38901"
LIB = "experiments/arti-p4-network/files/p4-network/src/lib.rs"

def main(base, parent):
    with tempfile.TemporaryDirectory(dir=parent, prefix="old54-") as temp:
        lab = Path(temp, "src")
        subprocess.run([sys.executable, "-B", HERE / "prepare.py", base, lab], check=True)
        corrected = (lab / "p4-network/src/lib.rs").read_text()
        old = subprocess.check_output(["git", "show", f"{REVIEW}:{LIB}"], cwd=HERE).decode()
        # Copy only the test fixture plumbing. The old gate, retirement loop,
        # thread join and return stay in the code under test.
        fixture = corrected[corrected.index("#[cfg(test)]\n#[derive(Clone)]\nstruct OuterFixture"):
                            corrected.index("/// Return the logical status")]
        old = old.replace("/// Board ABI.", fixture + "/// Board ABI.")
        old = old.replace("mode: u32) -> i32 {", "mode: u32, _unused: &mut *mut ()) -> i32 {", 1)
        old = old.replace("    let record = unsafe", "    let fixture = OUTER_FIXTURE.take();\n    let record = unsafe", 1)
        old = old.replace("diagnostic(&record, ms, mode)", "diagnostic(&record, ms, mode, fixture)", 1)
        old = old.replace("mode: u32) -> Result<(), i32> {", "mode: u32, fixture: Option<OuterFixture>) -> Result<(), i32> {", 1)
        injection = corrected[corrected.index("    #[cfg(test)]\n    let (provider, gate, beats)"):corrected.index("    rt.block_on(async")]
        old = old.replace("    rt.block_on(async", injection + "    rt.block_on(async", 1)
        old = old.replace("                        let now = Instant::now();",
                          "                        if let Some(count) = &beats { count.fetch_add(1, std::sync::atomic::Ordering::Release); }\n                        let now = Instant::now();", 1)
        # Type-only shim for code beyond the assertion. This must never execute.
        old += '\nunsafe fn network_retire(_: &mut *mut (), _: u32) -> i32 { panic!("unexpected retirement shim") }\nmod outer_test;\n'
        (lab / "p4-network/src/lib.rs").write_bytes(old.encode())
        run = subprocess.run(["cargo", "test", "--target-dir", str(Path(temp, "target")), "--locked", "-p", "p4-network", "--features", "channel",
                              "--lib", "outer_test::outer_cancellation_with_live_worker", "--", "--exact", "--nocapture"],
                             cwd=lab, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = run.stdout.decode("utf-8", errors="replace")
        for line in output.splitlines():
            if line.startswith(("outer rc=", "test result:")) or "outer cancellation exceeded" in line:
                print(line)
        if run.returncode != 101 or "outer rc=33" not in output or "outer cancellation exceeded 500 ms" not in output:
            raise RuntimeError("previous behavior did not fail the intended assertion: " + output[-1800:])
        print("EXPECTED FAILURE: reviewed outer join returned after physical retirement")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path, help="verified #049 base")
    p.add_argument("parent", type=Path, help="existing directory for a disposable source lab")
    args = p.parse_args()
    main(args.base, args.parent)
