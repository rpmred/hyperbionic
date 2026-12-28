#!/bin/sh
# Build the opt-in engine without overwriting the standard lab libraries.
set -eu
llvm="${ANDROID_NDK_HOME:?Set ANDROID_NDK_HOME to the locked NDK}/toolchains/llvm/prebuilt/darwin-x86_64/bin"
out="$PWD/.build/stack/experiment"
python3 tools/prepare.py .build/linux "$out"
make -s -j4 -f vendor/tawcroot/Makefile ABI=aarch64 NDK_BIN="$llvm" OUT="$out" \
    EXTRA_CFLAGS="-DTAWC_PREPARED -DTAWC_STACK_CALLS -I.build/stack/experiment" \
    PROD_CC_STAMP= PROD_LD_STAMP= tawcroot
