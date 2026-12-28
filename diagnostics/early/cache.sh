#!/bin/sh
# After ./hb build, import the output directory and run "sh run.sh".
set -eu
out=$1
mkdir -p "$out"
cp .build/tawc/.obj/prod/tawcroot/src/strings.c.o "$out"
"$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/darwin-x86_64/bin/clang" \
    --target=aarch64-linux-android34 -O2 -ffreestanding -fno-stack-protector \
    -Wall -Wextra -Werror -fno-strict-aliasing -D_GNU_SOURCE -ffunction-sections \
    -Ivendor/tawcroot/include -Ivendor/tawcroot/src \
    -c diagnostics/early/cache.c -o "$out/check.o"
cat >"$out/run.sh" <<'GUEST'
set -eu
gcc -Wl,--gc-sections check.o strings.c.o -o "$HB_BUILD/check"
"$HB_BUILD/check"
echo "cache=ok"
GUEST
