# ts.sh "<timestamped engines>" [children]: medians of the start's steps, engines taking turns
D=/data/local/tmp/gr-tawc; R=$D/root; cd $R; B="-b /dev:/dev -b /proc:/proc --"; g=/work/nop; [ "$2" ] && g="/work/zprobe tree"
for e in $1; do chmod 755 $D/$e; for k in 1 2 3; do $D/$e -r $R $B /work/nop 2>/dev/null; done; done
for m in 40 10; do for i in 1 2; do for e in $1; do echo "mask $m $e $(taskset $m $D/ts 200 $D/$e -r $R $B $g | grep '\.\.')"; done; done; done
