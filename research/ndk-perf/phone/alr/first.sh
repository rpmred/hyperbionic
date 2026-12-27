. /data/local/tmp/gr-alr/env.sh; cd $D/t; P=$R/usr/lib/alr/libalr_preload.so
G=$D/t/gate; N=300
one() { ALR_X=$2 $G $1 run vs $N /usr/local/bin/alrexec; }
echo "stops:"; ALR_LOG=2 $G $D/prefix/bin/alr run vs 100 /usr/local/bin/alrexec 2>&1 | grep "alr supervisor"
for r in 1 2 3; do
 echo "base $(one $D/prefix/bin/alr 0) | exp0 $(one ./alrx 0) noexit $(one ./alrx 1) +spin $(one ./alrx 3) +follow $(one ./alrx 5) +coloc $(one ./alrx 9) +coloc+spin $(one ./alrx 11) | nofilter $($D/prefix/bin/alr run vs $N /usr/local/bin/alrexec) nosup $($D/prefix/bin/alr run --no-supervisor vs $N /usr/local/bin/alrexec 2>/dev/null)"
done
echo "one core:"; for c in 1 4 6; do m=$(printf %x $((1<<c))); echo "cpu$c base $(taskset $m $G $D/prefix/bin/alr run vs $N /usr/local/bin/alrexec) nosup $(taskset $m $D/prefix/bin/alr run --no-supervisor vs $N /usr/local/bin/alrexec 2>/dev/null)"; done
for p in base v1 v2 base v1 v2; do cp pre_$p.so $P; echo "preload $p: $(one ./alrx 1) nosup $($D/prefix/bin/alr run --no-supervisor vs $N /usr/local/bin/alrexec 2>/dev/null)"; done
for p in t t2; do cp pre_$p.so $P; for i in 1 2 3 4 5; do alr run -e ALR_T=1 /usr/local/bin/alrexec 2>&1; done | tr '\n' ' '; for i in 1 2 3 4 5; do alr run -e ALR_T=1 /usr/bin/git --version 2>&1 | grep init; done | tr '\n' ' '; echo; done
cp pre_c2.so $P; alr run /bin/ls / 2>&1 | grep -c DIFF; alr run git --version 2>&1 | grep DIFF | head -3
cp pre_base.so $P
