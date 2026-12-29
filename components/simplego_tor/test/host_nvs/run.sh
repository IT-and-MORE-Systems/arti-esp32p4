#!/bin/sh
# #179 host test: a power cut while ESP-IDF's own NVS replaces Tor's Guard state, with and without tools/cmake/nvs_page_fix.cmake.
#   sh run.sh [IDF_PATH]   (default D:/SimpleGo/esp-idf/v6.1.1; on Windows: wsl -d Ubuntu -- sh run.sh /mnt/d/SimpleGo/esp-idf/v6.1.1)
# The line changed is read from the cmake file the build uses. Passes if nothing is lost with it and something is without it.
# SPDX-License-Identifier: AGPL-3.0
set -e
here=$(cd "$(dirname "$0")" && pwd)
idf=${1:-${IDF_PATH:-D:/SimpleGo/esp-idf/v6.1.1}}
nvs="$idf/components/nvs_flash"
fix="$here/../../../../tools/cmake/nvs_page_fix.cmake"
out="$here/build"
rm -rf "$out"; mkdir -p "$out/stock" "$out/fix"
inc="-I$here/stubs -I$nvs/include -I$nvs/private_include -I$nvs/src"
cxx() { ${CXX:-g++} -std=gnu++20 -c -O1 -w -DESP_PLATFORM $inc "$1" -o "$2"; }
for f in "$nvs"/src/*.cpp; do
    case "$f" in */nvs_cxx_api.cpp) continue ;; esac
    cxx "$f" "$out/stock/$(basename "$f" .cpp).o"
done
a=$(sed -n 's/^ *set(old "\(.*\)")\r*$/\1/p' "$fix")
b=$(sed -n 's/^ *set(new "\(.*\)")\r*$/\1/p' "$fix")
[ -n "$a" ] && [ "$(grep -cF "$a" "$nvs/src/nvs_page.cpp")" = 1 ] || { echo "FAIL: nvs_page.cpp is another one"; exit 1; }
sed "s/$a/$b/" "$nvs/src/nvs_page.cpp" > "$out/fix/nvs_page.cpp"
cxx "$out/fix/nvs_page.cpp" "$out/fix/nvs_page.o"
${CC:-gcc} -c -O1 -Wall -Wextra -I"$here/stubs" -I"$nvs/include" "$here/test_nvs_cut.c" -o "$out/test.o"
rest=""
for o in "$out"/stock/*.o; do case "$o" in */nvs_page.o) ;; *) rest="$rest $o" ;; esac; done
${CXX:-g++} "$out/test.o" "$out/stock/nvs_page.o" $rest -o "$out/test_stock"
${CXX:-g++} "$out/test.o" "$out/fix/nvs_page.o" $rest -o "$out/test_fix"
echo "--- ESP-IDF's nvs_page.cpp as it is"
if "$out/test_stock"; then echo "FAIL: nothing is lost without the fix, so this test shows nothing"; exit 1; fi
echo "--- with tools/cmake/nvs_page_fix.cmake"
"$out/test_fix"
