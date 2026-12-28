#!/bin/sh
# Run in a fresh Workbench project on the prepared source-build image.
set -eu
out=$HB_BUILD
gcc -O2 -Wall -Wextra -Werror calls.c -o "$out/calls"
node=/work/projects/node-source/node-v26.15.1/out/Release/node
sqlite=/work/projects/node-source/node-v26.15.1/deps/sqlite/sqlite3.c
"$out/calls" "$node" -e 'for(let i=0;i<16;i++)require("fs").fstatSync(1)'
"$out/calls" gcc -O1 -c "$sqlite" -o "$out/sqlite.o"
sha256sum "$out/sqlite.o"
cd /work/projects/monaco
# Keep the fixture's published dist out of this diagnostic.
sed "s|'dist|'$out/dist|g" build.cjs > "$out/build.stdin"
"$out/calls" "$node" --max-old-space-size=2304 - "$node" < "$out/build.stdin"
