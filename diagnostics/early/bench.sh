#!/bin/sh
# From the project root after ./hb build. Import the resulting directory
# into Workbench and run "sh run.sh" in it.
set -eu
out=$1
src=.build/tawc/.obj/prod/tawcroot/src
mkdir -p "$out"
cp "$src/strings.c.o" "$src/loader_elf.c.o" vendor/tawcroot/include/loader_elf.h \
    .build/tawc/prepared.h diagnostics/early/plans.c "$out"
"$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/darwin-x86_64/bin/clang" \
    --target=aarch64-linux-android34 -O2 -ffreestanding -fno-stack-protector \
    -mgeneral-regs-only -fno-strict-aliasing -Ivendor/tawcroot/include -I"$out" \
    -c diagnostics/early/loop.c -o "$out/loop.o"
cat >"$out/run.sh" <<'GUEST'
set -eu
gcc -O2 -Wall -Wextra -Werror plans.c *.o -o "$HB_BUILD/plans"
"$HB_BUILD/plans" /bin/sh /usr/bin/gcc /usr/bin/as /usr/bin/ld \
    /usr/libexec/gcc/aarch64-linux-gnu/14/cc1 /opt/node/bin/node \
    /opt/go/bin/go /opt/python/bin/python3
GUEST
