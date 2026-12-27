# det.sh <rounds> "<engines>"
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
R=$HOME/root; mkdir -p $R/w256; for i in $(seq 0 255); do printf 'abcd' > $R/w256/$(printf %03d $i).txt; done
gcc-14 -O2 -static -w -o $R/work/detail ${PERF_SCRATCH}/vmshare/detail.c; gcc-14 -O2 -static -w -o $R/work/probe ${PERF_SCRATCH}/vmshare/probe.c
cd $R; rm -f /tmp/d_*; for r in $(seq 1 $1); do for e in native $2; do
 if [ $e = native ]; then (cd $R; $R/work/detail $R/w256 $R/work/probe $r) >> /tmp/d_$e; else $HOME/b/$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev -- /work/detail /w256 /work/probe $r >> /tmp/d_$e; fi; done; done
python3 - native $2 <<'P'
import sys,statistics as st
N="list stat open read fdstat pread cwdstat cwdopen fork exec".split(); C=[256]*8+[8,8]
print(f"{'us/call':8}"+"".join(f"{e:>10}" for e in sys.argv[1:]))
D={e:[list(map(int,l.split()))[2:] for l in open('/tmp/d_'+e)] for e in sys.argv[1:]}
for i,n in enumerate(N): print(f"{n:8}"+"".join(f"{st.median(r[i] for r in D[e])/C[i]/1000:10.2f}" for e in D))
P
