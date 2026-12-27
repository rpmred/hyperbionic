#!/bin/bash
# quiet.sh: the timings that need the phone to themselves. Waits until nobody has used it for 60 s and it isn't warm.
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
S=${PERF_SCRATCH}; Q=$S/quiet; mkdir -p $Q; export PHONE_WAIT=${PHONE_WAIT:-80000} PHONE_QUIET=60; unset PHONE_SHARE; P=$S/phone
$P sh -c 'until [ "$(adb shell dumpsys thermalservice | sed -n "s/Thermal Status: //p" | head -1)" = 0 ]; do sleep 5; done; adb shell cat /proc/loadavg' > $Q/start.txt 2>&1 || { echo "never free"; exit 1; }
export PHONE_QUIET=5
$P adb shell sh /data/local/tmp/gr-tawc/tawc6.sh 100 > $Q/tawc.txt 2>&1; echo "tawc $?"
for r in 1 2 3 4 5; do $P adb shell sh /data/local/tmp/gr-alr/t/time.sh $r >> $Q/alr.txt 2>&1; echo "alr $r $?"; done
cd $S/bx; for r in 1 2 3 4 5 6 7 8; do $P ./rounds.sh $r $r >> $Q/bx-x.txt 2>&1; echo "x $r $?"
  o="before after"; [ $((r % 2)) = 0 ] && o="after before"; for v in $o; do $P adb shell sh /data/local/tmp/gr-bionicx/work.sh $v time 2>&1 | sed "s/^/$r /" >> $Q/bx-r.txt; done; done
echo finished
