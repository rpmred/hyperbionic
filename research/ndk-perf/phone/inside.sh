D=/data/local/tmp/gr-tawc; R=$D/root; W=$R/work; cd $R; cp -f $D/inside work/; chmod 755 work/inside; B="-b /dev:/dev -b /proc:/proc --"
for e in $2; do for k in 1 2 3; do $D/$e -r $R $B /work/inside /wz >/dev/null; done; done
i=0; while [ $i -lt $1 ]; do echo "native $(taskset 40 work/inside $R/wz)"; for e in $2; do echo "$e $(taskset 40 $D/$e -r $R $B /work/inside /wz)"; done; i=$((i+1)); done
