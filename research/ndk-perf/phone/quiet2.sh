#!/bin/bash
# quiet2.sh: both copies of their app, 60 pairs, twice in opposite order, once quiet.sh is done and the phone is free and cool
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
S=${PERF_SCRATCH}; Q=$S/quiet_app; mkdir -p $Q; export PHONE_WAIT=80000 PHONE_QUIET=20; unset PHONE_SHARE
while pgrep -f "ph/quiet.sh" >/dev/null; do sleep 15; done
i=0; for x in a:direct b:direct b:linux a:linux b:direct a:direct a:linux b:linux; do i=$((i+1)); v=${x%%:*}
  $S/phone sh -c 'n=0; until [ "$(adb shell dumpsys thermalservice | sed -n "s/Thermal Status: //p" | head -1)" = 0 ] || [ $n -gt 60 ]; do sleep 5; n=$((n+1)); done; exec "$0" "$@"' $S/ph/variant.sh grtest.hyperbionic.$v $Q/$i-$v ${x#*:}:60 > $Q/$i-$v.log 2>&1; echo "$i $x $?"; cat $Q/$i-$v.log; done; echo finished
