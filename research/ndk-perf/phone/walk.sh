# walk.sh <rounds> "<engines>": the scored jobs natively and on each engine, taking turns; biggest core, then any core
D=/data/local/tmp/gr-tawc; R=$D/root; W=$R/work; cd $R; B="-b /dev:/dev -b /proc:/proc --"
for e in $2; do chmod 755 $D/$e; for k in 1 2 3; do $D/$e -r $R $B /work/nop; done; done
a() { w=$1; shift; n=$1; shift; g=$1; shift; o=""; for e in $E; do o="$o --next $D/$e -r $R $B $g"; done; $P $D/zb $N $w $n $o; }
N=$1; E=$2; echo "0 native, then: $E"
for P in "taskset 40" ""; do echo "cores: ${P:-any}"; a walk "$W/zprobe walk $R/wz" "/work/zprobe walk /wz"; a children "$W/zprobe tree" "/work/zprobe tree"; a start "$W/nop" "/work/nop"; done
