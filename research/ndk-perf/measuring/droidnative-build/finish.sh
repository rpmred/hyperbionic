#!/bin/bash
# finish.sh [rounds]: all remaining measurements on the phone, one short hold of the lock per round. Then: finish.sh clean
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
S=${PERF_SCRATCH}; B=$S/droidnative-build; R=/data/local/tmp/gr-droidnative
if [ "$1" = clean ]; then $S/phone adb shell "rm -rf $R; ls -d $R"; exit; fi
set -e; n=${1:-7}; out=$B/results; mkdir -p $out; rm -f $out/*
$S/phone sh -c "adb push $B/before/proot $R/proot-before && adb push $B/after/proot $R/proot-after && adb push $B/before/loader $R/loader && adb push $B/run.sh $B/time.sh $R/ && adb push $B/work.sh $B/mix $R/rootfs/root/ && adb shell 'cd $R && chmod 755 proot-* loader *.sh rootfs/root/mix; ps -A -o PID,NAME | grep proot-; true'" | tail -3
V='proot-before proot-after proot-after+PROOT_NO_SHARED_CORE'
for i in $(seq $n); do
  $S/phone adb shell "cd $R; ./time.sh 1 '$V' 'find du tar untar git'" >> $out/work.txt
  $S/phone adb shell "cd $R; ./time.sh 1 '$V' 'python shloop compile parfind parsh compute parcompute gzip nproc'" >> $out/work.txt
  # callers, computing processes, pause between calls in µs
  $S/phone adb shell "cd $R; for m in '1 0 0' '1 0 100' '1 0 5000' '4 0 0' '0 4 0' '1 3 0' '2 2 0'; do for v in proot-before proot-after; do echo \"\$m|\$v|\$(./run.sh \$v /root/mix 1.5 \$m)\"; done; done" >> $out/mix.txt
done
python3 -I $B/summary.py < $out/work.txt
python3 -I - $out/mix.txt <<'P'
import sys, collections, statistics as st
d=collections.defaultdict(list)
for l in open(sys.argv[1]):
    m,v,r=l.strip().split("|"); d[m,v].append([float(x) for x in r.split()])
print("callers computing pause | engine | calls/s median (range) | computed/s median (range)")
for (m,v),r in d.items(): print(m,"|",v,"|"," | ".join("%.0f (%.0f-%.0f)"%(st.median(c),min(c),max(c)) for c in zip(*r)))
P
