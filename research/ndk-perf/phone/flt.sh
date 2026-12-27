D=/data/local/tmp/gr-tawc; R=$D/root; cd $R; chmod 755 $D/flt; B="-b /dev:/dev -b /proc:/proc --"; F="taskset 40 $D/flt 60"
echo "native walk:  $($F work/zprobe walk $R/wz)"; echo "native nop:   $($F work/nop)"
for e in ${1:-hbrev}; do echo "$e walk: $($F $D/$e -r $R $B /work/zprobe walk /wz)"; echo "$e nop:  $($F $D/$e -r $R $B /work/nop)"; echo "$e tree: $($F $D/$e -r $R $B /work/zprobe tree)"; done
echo "native tree:  $($F work/zprobe tree)"
ls -la $D | grep -E "cache|shim"; ls $D/*.shim 2>/dev/null | head -12; df $D | tail -1; mount | grep " /data " | cut -c1-200
