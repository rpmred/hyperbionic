#!/bin/bash
# timing.sh <good rounds>: scored program on the phone in quiet gaps; an interrupted go is thrown away
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
S=${PERF_SCRATCH}; ok=0; bad=0; rm -f $S/ph/timing.txt
while [ $ok -lt $1 ] && [ $bad -lt 60 ]; do
  if PHONE_QUIET=3 PHONE_WAIT=3000 $S/phone adb shell 'cd /data/local/tmp/gr-tawc; dumpsys battery | grep -m1 temperature; sh zp.sh time 100' > $S/ph/go.txt 2> $S/ph/go.err; then ok=$((ok+1)); { date +%T; cat $S/ph/go.txt; } >> $S/ph/timing.txt; else bad=$((bad+1)); fi
done
echo "$ok good, $bad thrown away"; tail -2 $S/ph/go.err; cat $S/ph/timing.txt
