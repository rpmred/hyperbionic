#!/bin/zsh
# Every phone step, each in its own short hold of the lock.
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
cd ${PERF_SCRATCH}/bx; P=${PERF_SCRATCH}/phone
$P sh -c 'for v in before after; do adb install -r -t app-$v/app/build/outputs/apk/debug/app-debug.apk | tail -1; done; for v in before after; do echo == check $v; ./xrun.sh check $v; done' > o-check.txt 2>&1
$P sh -c 'adb shell mkdir -p /data/local/tmp/gr-bionicx/r /data/local/tmp/gr-bionicx/t && adb push root.tar contract-before.tar contract-after.tar rt-before.so rt-after.so work.sh /data/local/tmp/gr-bionicx/ | tail -1; adb shell "cd /data/local/tmp/gr-bionicx/r && tar xf ../root.tar; cd .. && rm root.tar; for v in before after; do tar xf contract-\$v.tar && rm contract-\$v.tar; done; du -sh ."' > o-push.txt 2>&1
$P adb shell "cd /data/local/tmp/gr-bionicx; sh work.sh before setup; sh work.sh before check > c1; rm -f r/etc/resolv.conf; sh work.sh after check > c2; sed s/rt-before/rt-after/ c1 | diff - c2 && echo same; wc -l c1; head -70 c1; for v in before after; do sh work.sh \$v contract; done" > o-same.txt 2>&1
rm -f x-results.txt r-results.txt
for r in 1 2 3 4 5 6 7 8; do
  $P ./rounds.sh $r $r >> x-results.txt 2>&1
  o="before after"; [ $((r % 2)) = 0 ] && o="after before"
  for v in ${=o}; do $P adb shell sh /data/local/tmp/gr-bionicx/work.sh $v time 2>&1 | sed "s/^/$r /" >> r-results.txt; done
done
$P sh -c 'adb uninstall grtest.bionicx.before; adb uninstall grtest.bionicx.after; adb shell rm -rf /data/local/tmp/gr-bionicx' > o-cleanup.txt 2>&1
echo finished; wc -l x-results.txt r-results.txt
