D=/data/local/tmp/gr-tawc; R=$D/root; cd $R; W=$R/work; cp -f $D/steps work/; chmod 755 work/steps
echo "address first: 0 one exec more, filters of 3, 101, 201, 433; then number first: 100, 200"
for m in 40 10; do taskset $m $D/zb 150 start $W/steps 0 0 $W/nop --next $W/steps 0 3 $W/nop --next $W/steps 0 101 $W/nop --next $W/steps 0 201 $W/nop --next $W/steps 0 433 $W/nop --next $W/steps 0 100 $W/nop --next $W/steps 0 200 $W/nop; done
