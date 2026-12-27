# zp.sh "<engines>": the scored program (static musl): traps, kernel calls, and time per walk8/exec8/fork8
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
S=${PERF_SCRATCH}/vmshare; R=$HOME/root; cp $S/zprobe $R/work/zprobe; chmod 755 $R/work/zprobe
for e in $1; do [ -f $S/bin/$e/tawcroot ] && { mkdir -p ~/b/n_$e; cp $S/bin/$e/tawcroot ~/b/n_$e/; }; done
cd $R; ./work/zprobe setup $R/wz >/dev/null
for e in $1; do T="$HOME/b/n_$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev --"
 $T /work/zprobe walk /wz; $T /work/zprobe walk /wz; $T /work/zprobe tree; echo "rc $?"
 strace -f -o /tmp/zs $T /work/zprobe walk /wz >/dev/null; echo "$e walk: $(grep -c SIGSYS /tmp/zs) traps, $(grep -vc -- '---\|+++' /tmp/zs) kernel calls"; grep -B1 SIGSYS /tmp/zs | grep -v SIGSYS | sed 's/^[0-9]* *//; s/(.*//' | sort | uniq -c | sort -rn | head -8
 strace -f -o /tmp/zs $T /work/zprobe tree >/dev/null; echo "$e tree: $(grep -c SIGSYS /tmp/zs) traps, $(grep -vc -- '---\|+++' /tmp/zs) kernel calls"; done
