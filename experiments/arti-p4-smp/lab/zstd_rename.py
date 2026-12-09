"""#086: list the zstd symbols the Tor archive defines in its C objects, as an
objcopy --redefine-syms file that gives them the prefix sgtor_. The SimpleGo
core links its own zstd (components/zstd); with the prefix each side keeps
its own version and nothing is resolved across."""
import re
import subprocess
import sys

archive, nm, out = sys.argv[1:4]
names = set()
text = subprocess.run([nm, "-A", "--defined-only", "-g", archive], capture_output=True, text=True).stdout
pat = re.compile(r"^(ZSTD|ZSTDMT|ZDICT|HUF|FSE|HIST|POOL|ERR|XXH|ZSTD_XXH|COVER|divsufsort|divbwt)|^g_ZSTD_|^g_debuglevel$")
for line in text.splitlines():
    member, _, rest = line.rpartition(":")
    parts = rest.split()
    if len(parts) == 3 and not member.endswith(".rcgu.o") and pat.search(parts[2]):
        names.add(parts[2])
with open(out, "w", newline="\n") as f:
    for n in sorted(names):
        f.write(f"{n} sgtor_{n}\n")
print(len(names))
