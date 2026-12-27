# vmtest.sh [filter]: rebuild harness.patch, build the engine suite from hb_clone, run it in the VM
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
S=${PERF_SCRATCH}; V=$S/vmshare; T=$S/hb_t; cd $S/hb_clone
(cd $T; { diff -ruN -x fast_stubs.c orig/tawcroot/tests mine/tawcroot/tests || true; } | sed -E 's/^((---|\+\+\+) [^[:space:]]+)[[:space:]].*/\1/; /^diff -ruN/d') > tests/engine/harness.patch
export ANDROID_NDK_HOME=/opt/homebrew/share/android-commandlinetools/ndk/28.2.13676358
rm -rf $V/e_fixed; mkdir -p $V/e_fixed; tests/engine/run.sh build $V/e_fixed 2>&1 | grep -E "rror|warning|\*\*\*" | head -20
rm -rf $V/tr; mkdir -p $V/tr/tests/engine $V/tr/vendor; cp tests/engine/{run.sh,strings.c} $V/tr/tests/engine/; cp -R vendor/tawcroot $V/tr/vendor/
limactl shell --workdir / tawc-test sudo bash $V/tr/tests/engine/run.sh run $V/e_fixed "$@" > $S/e_fixed.txt 2>&1; echo "exit $?"
grep -aE "not true|want|^FAIL|^ran|without a trap|insns|rror:" $S/e_fixed.txt | cut -c1-170 | head -40
