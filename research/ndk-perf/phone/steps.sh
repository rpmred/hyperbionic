D=/data/local/tmp/gr-tawc; R=$D/root; cd $R; W=$R/work; cp -f $D/steps work/; chmod 755 work/steps $D/hbA; B="-b /dev:/dev -b /proc:/proc --"
for e in hbnow hbA; do for k in 1 2 3; do $D/$e -r $R $B /work/nop; done; done
for m in 40 10; do echo "mask $m: 0 native, 1 one exec more, 2 two more, 3 one more and a filter of 1, 4 filter of 432, 5 theirs, 6 mine"
taskset $m $D/zb 150 start $W/nop --next $W/steps 0 0 $W/nop --next $W/steps 1 0 $W/nop --next $W/steps 0 2 $W/nop --next $W/steps 0 432 $W/nop --next $D/hbnow -r $R $B /work/nop --next $D/hbA -r $R $B /work/nop
taskset $m $D/zb 100 walk $W/zprobe walk $R/wz --next $D/hbnow -r $R $B /work/zprobe walk /wz --next $W/nop --next $D/hbA -r $R $B /work/zprobe walk /wz; done
