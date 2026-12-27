# time.sh ROUND: both engines take turns at the same work, in ms
. /data/local/tmp/gr-alr/env.sh; cd $D/t; P=$R/usr/lib/alr/libalr_preload.so
[ -d $R/tmp/repo/.git ] || $D/prefix/bin/alr run sh -c 'mkdir -p /tmp/repo; cd /tmp/repo; export HOME=/tmp; git init -q; git config user.name t; git config user.email t@example.com; cp -r /usr/lib/python3.12 lib; git add -A; git commit -qm x'
use() { cp pre_$1.so $P.new; chmod 755 $P.new; mv $P.new $P; }
o="base new"; [ $(($1 % 2)) = 0 ] && o="new base"
for v in $o $o $o; do e=$D/prefix/bin/alr; [ $v = new ] && e=$D/t/alrn; use $v; G="./gate $e run"
t() { n=$1; shift; s=$(date +%s%N); "$@" > /dev/null 2>&1 || n="$n(FAILED)"; echo "$v|$n|$((($(date +%s%N) - s) / 1000))"; }
echo "$v|start us|$($G vs 300 /usr/local/bin/alrexec)"
t "one start" $G true
t "git status" $G sh -c 'cd /tmp/repo; git status --short'
t "100 starts in sh" $G sh -c 'i=0; while [ $i -lt 100 ]; do /usr/bin/basename /a/b/$i; i=$((i+1)); done'
t "5 python starts" $G sh -c 'for i in 1 2 3 4 5; do python3 -c "import json, socket, subprocess"; done'
t "find" $G find /usr -name nothing
t "compile 12 files, 4 at once" $G sh -c 'mkdir -p /tmp/cc; cd /tmp/cc; seq 12 | xargs -P 4 -I{} sh -c "echo \"int f{}(int x){return x*{};}\" > f{}.c; gcc -O2 -c f{}.c"'
done; use base
