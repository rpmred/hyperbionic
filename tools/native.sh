#!/usr/bin/env bash
set -euo pipefail
out="$PWD/.build"
abi="$out/lib/arm64-v8a"
llvm="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/darwin-x86_64/bin"
mkdir -p "$abi" "$out/symbols"
cmake -S . -B "$out/native" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$PWD/sdk/hyperbionic.cmake" -DSQL="$out/sqlite" -DCMAKE_BUILD_TYPE=Release
cmake --build "$out/native" -j4
for f in hb native sqlcli answer; do
    cp "$out/native/lib$f.so" "$out/symbols/"
    "$llvm/llvm-strip" -o "$abi/lib$f.so" "$out/native/lib$f.so"
done
zig cc -target aarch64-linux-musl -static -O2 -Wall -Werror -Wl,-z,max-page-size=16384 tests/native/development.c -o "$out/symbols/libprobe.so"
"$llvm/llvm-strip" "$out/symbols/libprobe.so" -o "$abi/libprobe.so"
rm -rf "$out/tawc"
python3 tools/prepare.py "$out/linux" "$out/tawc"
make -s -j4 -f vendor/tawcroot/Makefile ABI=aarch64 NDK_BIN="$llvm" OUT="$out/tawc" EXTRA_CFLAGS="-DTAWC_PREPARED -I.build/tawc" PROD_CC_STAMP= PROD_LD_STAMP= tawcroot
cp "$out/tawc/libtawcroot.so" "$abi/"
