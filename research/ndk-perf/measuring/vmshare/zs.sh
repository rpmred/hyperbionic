R=$HOME/root; cat > /tmp/nop.c <<'C'
int main(void){return 0;}
C
gcc-14 -O2 -static -o $R/work/nop /tmp/nop.c; cd $R; rm -f /tmp/zn_*
for i in $(seq 1 300); do for e in native $1; do [ $e = native ] && c="$R/work/nop" || c="$HOME/b/n_$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev -- /work/nop"; taskset 2 /tmp/run $c >> /tmp/zn_$e; done; done
for e in native $1; do sort -n /tmp/zn_$e | awk -v e=$e '{a[NR]=$1} END{printf "%-8s start+exit median %d us, p95 %d\n",e,a[int(NR/2)],a[int(NR*.95)]}'; done
strace -f -o /tmp/zs $HOME/b/n_hb2/tawcroot -r $R -b /proc:/proc -b /dev:/dev -- /work/nop; wc -l < /tmp/zs; strace -f -T -o /tmp/zs $HOME/b/n_hb2/tawcroot -r $R -b /proc:/proc -b /dev:/dev -- /work/nop; cut -c1-130 /tmp/zs
