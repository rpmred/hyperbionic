# detail.sh <rounds> "<engines>" [cpu mask]: hyperbionic's detail.c, native and on each engine, order rotated
D=/data/local/tmp/gr-tawc; R=$D/root; W=$R/root/w; T="${3:+taskset $3}"
[ -f $W/255.txt ] || { mkdir -p $W; i=0; while [ $i -lt 256 ]; do printf abcd > $W/$(printf %03d $i).txt; i=$((i+1)); done; }
[ -f $R/root/repo/a/b/c/d/w/255.txt ] || { mkdir -p $R/root/repo/a/b/c/d; cp -r $W $R/root/repo/a/b/c/d/w; }
cp -f $D/detail $D/hbprobe $R/root/; chmod 755 $R/root/detail $R/root/hbprobe; cd $R/root
i=0; while [ $i -lt $1 ]; do
  echo "native $($T $R/root/detail $W $R/root/hbprobe $i)"
  for e in $2; do echo "$e $($T $D/$e -r $R -b /dev:/dev -b /proc:/proc -- /root/detail /root/w /root/hbprobe $i)"; done
i=$((i+1)); done
