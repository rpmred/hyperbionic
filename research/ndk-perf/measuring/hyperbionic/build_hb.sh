#!/bin/zsh
# build_hb.sh <tree> <output dir>: hyperbionic's flags (vendor/tawcroot/Makefile, ABI=aarch64)
set -e
B=/opt/homebrew/share/android-commandlinetools/ndk/31.0.16996043/toolchains/llvm/prebuilt/darwin-x86_64/bin
CC=$B/aarch64-linux-android29-clang; T=$1/tawcroot; O=$2; rm -rf $O/obj; mkdir -p $O/obj
CF=(-O2 -fno-strict-aliasing -fno-stack-protector -fvisibility=hidden -fno-exceptions -fno-asynchronous-unwind-tables -ffreestanding -Wall -Wextra -Werror -Wframe-larger-than=1024 -D_GNU_SOURCE -I$T/include -mno-outline-atomics -mgeneral-regs-only -ffunction-sections -fdata-sections -mno-global-merge ${=EXTRA:-})
for f in $T/src/*.c $T/src/arch/aarch64_stub.S $T/src/arch/aarch64_loader_jump.S; do $CC $CF -c $f -o $O/obj/${f:t}.o & done; wait
LF=(-static -nostdlib -nostartfiles -Wl,--build-id=none -Wl,-z,noexecstack -Wl,-z,max-page-size=16384 -Wl,-z,norelro -Wl,--no-rosegment -Wl,--symbol-ordering-file=$T/src/hot.order -Wl,--no-warn-symbol-ordering -Wl,--image-base=0x2000000000)
$CC $LF $O/obj/*.o -o $O/tawcroot.sym; $B/llvm-strip $O/tawcroot.sym -o $O/tawcroot; command ls -la $O/tawcroot
