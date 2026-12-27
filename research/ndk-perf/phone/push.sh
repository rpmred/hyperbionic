: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
set -e; D=/data/local/tmp/gr-tawc
adb push -q ${PERF_SCRATCH}/vmshare/bin/now/tawcroot $D/hbnow; adb push -q ${PERF_SCRATCH}/vmshare/bin/review/tawcroot $D/hbrev; adb push -q ${PERF_SCRATCH}/vmshare/zprobe ${PERF_SCRATCH}/vmshare/detached ${PERF_SCRATCH}/ph/nop ${PERF_SCRATCH}/ph/zb ${PERF_SCRATCH}/ph/zp.sh $D/
adb shell "cd $D; chmod 755 hbnow hbrev zprobe nop detached zb; sh zp.sh check"
