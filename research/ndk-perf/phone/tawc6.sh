# tawc6.sh ROUNDS: program starts and walks: native, TAWC as it is, TAWC with all six patches
D=/data/local/tmp/gr-tawc; R=$D/root; W=$R/work; cd $R; chmod 755 $D/tb0 $D/tb6; B="-b /dev:/dev -b /proc:/proc --"
for e in tb0 tb6; do for k in 1 2 3; do $D/$e -r $R $B /work/nop || echo failed; done; done
for P in "taskset 40" ""; do echo "cores: ${P:-any}. 0 native, 1 before, 2 after"
$P $D/zb $1 start $W/nop --next $D/tb0 -r $R $B /work/nop --next $D/tb6 -r $R $B /work/nop
$P $D/zb $1 children $W/zprobe tree --next $D/tb0 -r $R $B /work/zprobe tree --next $D/tb6 -r $R $B /work/zprobe tree
$P $D/zb $1 walk $W/zprobe walk $R/wz --next $D/tb0 -r $R $B /work/zprobe walk /wz --next $D/tb6 -r $R $B /work/zprobe walk /wz; done
