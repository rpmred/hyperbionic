D=/data/local/tmp/gr-tawc; R=$D/root; W=$R/work; cd $R; B="-b /dev:/dev -b /proc:/proc --"; chmod 755 $D/ts $D/hbtsE; ls -la work | awk '{print $5,$8}'
for k in 1 2 3; do $D/hbtsE -r $R $B /work/nop 2>/dev/null; done
for i in 1 2; do for g in "nop" "zprobe child" "zprobe walk /wz" "inside /wz"; do n=$(echo "$g" | sed "s#/wz#$R/wz#"); echo "native $g $(taskset 40 $D/ts 100 work/$n | grep '\.\.')"; echo "engine $g $(taskset 40 $D/ts 100 $D/hbtsE -r $R $B /work/$g | grep '\.\.')"; done; done
