. /data/local/tmp/gr-alr/env.sh; cd $D/t; P=$R/usr/lib/alr/libalr_preload.so; cp job.sh $R/tmp/job.sh
use() { cp $1 $P.new && chmod 755 $P.new && mv $P.new $P; }
for v in base new; do e=$D/prefix/bin/alr; [ $v = new ] && e=$D/t/alrn; use pre_$v.so; ./gate $e run sh /tmp/job.sh > out.$v 2> err.$v; echo "$v: status $?, $(wc -l < out.$v) lines, $(wc -l < err.$v) on stderr"; ALR_LOG=2 ./gate $e run vs 100 /usr/local/bin/alrexec 2>&1 | grep -i "alr supervisor" | head -3; done
cmp out.base out.new && echo "same output"; diff err.base err.new > /dev/null && echo "same stderr"; ps -A -o NAME,ARGS | grep -E "gr-alr|alrn" | grep -vE "grep|sh /data" | head -5
