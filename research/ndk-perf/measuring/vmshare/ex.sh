: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
R=$HOME/root; gcc-14 -O2 -static -o $R/work/ex ${PERF_SCRATCH}/vmshare/ex.c; cd $R
[ -f $R/work/dyn ] || { echo 'int main(void){return 42;}' > /tmp/dyn.c; gcc-14 -O2 -o $R/work/dyn /tmp/dyn.c; }
for p in "probe child" dyn; do for k in 1 2; do echo "native $p: $(taskset 2 ./work/ex ${N:-1000} ./work/$p)"
for e in $1; do echo "$e $p: $(taskset 2 $HOME/b/$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev -b /sys:/sys -- /work/ex ${N:-1000} /work/$p)"; done; done; done
