D=/data/local/tmp/gr-tawc; R=$D/root; W=$R/work; cd $R; chmod 755 $D/hbF $D/hbnow $D/keepbench; export KEPT=$D/hbF; for e in hbnow hbF hbnow hbF; do $D/$e -r $R -b /dev:/dev -b /proc:/proc -- /work/zprobe walk /wz >/dev/null; done
echo "engine: ccaa425 started the usual way; kept: this branch"; dumpsys battery | grep -E "temperature"
for P in "taskset 40" ""; do echo "cores: ${P:-any}"; echo " nothing"; $P $D/keepbench $1 $D/hbnow $R $R $W/nop -- /work/nop; echo " walk"; $P $D/keepbench $1 $D/hbnow $R $R $W/zprobe walk $R/wz -- /work/zprobe walk /wz; echo " eight children"; $P $D/keepbench $1 $D/hbnow $R $R $W/zprobe tree -- /work/zprobe tree; done
ps -A -o NAME,ARGS | grep -i "instrument\|wangzan" | head -3; dumpsys power | grep mWakefulness=
