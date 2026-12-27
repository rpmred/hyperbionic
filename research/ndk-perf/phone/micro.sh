D=/data/local/tmp/gr-tawc; R=$D/root; cd $R; cp -f $D/micro work/; chmod 755 work/micro; f=$(ls wz | head -1); echo "file $f"; B="-b /dev:/dev -b /proc:/proc --"
for m in 1 10 40; do echo "mask $m"; for i in 1 2; do echo "native  $(taskset $m work/micro $R/wz $f)"; for e in tawcroot hbrev; do echo "$e $(taskset $m $D/$e -r $R $B /work/micro /wz $f)"; done; done; done
grep -E "Seccomp|JIT" /proc/self/status; cat /proc/sys/net/core/bpf_jit_enable 2>&1
