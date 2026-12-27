#!/bin/zsh
# build_tawc_tests.sh <tree> <out> <directory on the phone>: tawcroot-testhost, tests and fixtures for ABI=aarch64
B=/opt/homebrew/share/android-commandlinetools/ndk/31.0.16996043/toolchains/llvm/prebuilt/darwin-x86_64/bin
CC=$B/aarch64-linux-android29-clang; R=$1; T=$1/tawcroot; TS=$T/tests; O=$2; RUN=$3; CL=$R/deps/cleat; PROG=$TS/integration/programs
rm -rf $O; mkdir -p $O/o/{th,te} $O/programs
CF=(-O2 -fno-strict-aliasing -fno-stack-protector -fvisibility=hidden -fno-exceptions -fno-asynchronous-unwind-tables -ffreestanding -Wall -Wextra -Wframe-larger-than=1024 -D_GNU_SOURCE -I$T/include -mno-outline-atomics)
LF=(-static -nostdlib -nostartfiles -Wl,--build-id=none -Wl,-z,noexecstack -Wl,-z,relro -Wl,-z,max-page-size=16384 -Wl,--image-base=0x2000000000)
for f in $T/src/*.c $T/src/arch/aarch64_{stub,loader_jump}.S $TS/testhost/src/*.c; do $CC $CF -DTAWCROOT_TESTHOST=1 -I$TS/testhost/include -Wno-frame-larger-than -c $f -o $O/o/th/${f:t}.o & done; wait
$CC $LF $O/o/th/*.o -o $O/tawcroot-testhost
FX=(); for f in $PROG/*_aarch64.S; do n=${${f:t}%_aarch64.S}; FX+=$n; $CC -static -nostdlib -O2 -Wl,--build-id=none $f -o $O/programs/$n & done
for f in $PROG/*.c; do n=${${f:t}%.c}; FX+=$n; if [[ $n == static_* ]]; then $CC -static -nostdlib -ffreestanding -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables -fno-pie -O2 -Wl,--build-id=none $f -o $O/programs/$n & else x=(); [[ $n == dynamic_big_stack ]] && x=(-fstack-clash-protection); $CC -O2 $x -Wl,--build-id=none $f -o $O/programs/$n & fi; done; wait
$CC -O2 -Wl,--build-id=none $TS/handler/androidfilter/wrap.c -o $O/programs/wrap
FD=(); for n in ${(u)FX}; do FD+=("-DTAWCROOT_${(U)n}_BIN=\"$RUN/programs/$n\""); done
TF=(-std=c23 -O2 -fno-strict-aliasing -D_GNU_SOURCE -DTAWCROOT_FUZZ_OPENAT2 $=SAN -Wno-missing-braces -Wno-unused-function -Wno-format-zero-length -I$CL/include -I$CL/include/cleat -I$CL/stc/include -I$T/include -ffile-prefix-map=$R/= -DTAWCROOT_TESTHOST_BIN=\"$RUN/tawcroot-testhost\" -DTAWCROOT_PROD_BIN=\"$RUN/tawcroot\" -DTAWCROOT_ANDROID_FILTER_WRAP=\"$RUN/programs/wrap\" -DTAWCROOT_TEST_TMPDIR=\"$RUN/tt-rootless\" -DTAWCROOT_SRC_DIR=\"$T/src\" $FD)
i=0; for f in $CL/stc/src/*.c $CL/src/*.c $T/src/*.c $TS/{unit,hosted,handler,integration}/*.c; do i=$((i+1)); $CC $TF -c $f -o $O/o/te/$i-${f:t}.o & (( i % 12 == 0 )) && wait; done; wait
$CC -c $T/src/arch/aarch64_loader_jump.S -o $O/o/te/jump.o
$CC $O/o/te/*.o $=SAN -lm -pthread -o $O/tests
ls -la $O $O/programs | head -70
