# builds the engine's tests in $1 (a `run.sh build` folder) for the phone and puts them with the engine and test host in ph/suite
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
S=${PERF_SCRATCH}; N=/opt/homebrew/share/android-commandlinetools/ndk/31.0.16996043/toolchains/llvm/prebuilt/darwin-x86_64/bin; set -e
mkdir -p $S/ph/suite2; cd $1/src
make -s -k -j6 -f tawcroot/Makefile ABI=aarch64 CC=$N/aarch64-linux-android35-clang READELF=$N/llvm-readelf STRIP= OUT=$S/ph/suite2 RUN_DIR=/data/local/tmp/gr-tawc/su TEST_TMPDIR=/data/local/tmp/gr-tawc/su/tt-rootless \
  "TESTS_ARCH_CFLAGS=-Wno-everything -D_GNU_SOURCE -DTAWCROOT_FUZZ_OPENAT2" TESTS_SAN= PROD_CC_STAMP= PROD_LD_STAMP= TESTHOST_CC_STAMP= TESTHOST_LD_STAMP= TESTS_CC_STAMP= TESTS_LD_STAMP= FIX_STAMP= tests 2>&1 | head -20 | cut -c1-250
cp $S/ph/suite2/tests $S/ph/suite/tests; cp $1/android/libtawcroot-testhost.so $S/ph/suite/tawcroot-testhost; cp $1/android/libtawcroot.so $S/ph/suite/tawcroot; ls -la $S/ph/suite | tail -4
