# phase.sh <rounds> "<engines>" "<modes>": a native run before each engine, order rotated
D=/data/local/tmp/gr-tawc; R=$D/root; cd $R; cp -f $D/phase work/; chmod 755 work/phase; B="-b /dev:/dev -b /proc:/proc --"
for e in $2; do chmod 755 $D/$e; for k in 1 2; do $D/$e -r $R $B /work/nop; done; done
set -- $1 "$3" $2; n=$1; modes=$2; shift 2
i=0; while [ $i -lt $n ]; do for m in $modes; do for e in "$@"; do
  echo "$m native $(taskset 40 work/phase $R/wz 3 $m)"; echo "$m $e $(taskset 40 $D/$e -r $R $B /work/phase /wz 3 $m)"; done; done
  f=$1; shift; set -- "$@" $f; i=$((i+1)); done
