# zp.sh check | time <rounds>: the scored program natively and on each engine
D=/data/local/tmp/gr-tawc; R=$D/root; W=$R/work; cd $R; B="-b /dev:/dev -b /proc:/proc --"
if [ $1 = check ]; then
  mkdir -p $W; for f in zprobe nop detached; do cp -f $D/$f $W/$f; chmod 755 $W/$f; done
  [ -d $R/wz ] || $W/zprobe setup $R/wz
  echo "native: $($W/zprobe walk $R/wz) $($W/zprobe tree) $($W/detached)"
  for e in tawcroot hbnow hbrev; do for i in 1 2 3; do echo "$e: $($D/$e -r $R $B /work/zprobe walk /wz) $($D/$e -r $R $B /work/zprobe tree) $($D/$e -r $R $B /work/detached 2>&1; echo rc $?)"; done; done
  exit
fi
a() { w=$1; shift; n=$1; shift; g=$1; shift; o=""; for e in tawcroot hbnow hbrev; do o="$o --next $D/$e -r $R $B $g"; done; $D/zb $r $w $n $o; }
r=$2
a walk "$W/zprobe walk $R/wz" "/work/zprobe walk /wz"
a children "$W/zprobe tree" "/work/zprobe tree"
a start "$W/nop" "/work/nop"
