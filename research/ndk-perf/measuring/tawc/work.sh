D=/data/local/tmp/gr-tawc
R=$D/root; L=$R/usr/lib/aarch64-linux-gnu; N="$L/ld-linux-aarch64.so.1 --library-path $L"
cd $R/root
export HOME=/root LC_ALL=C PYTHONDONTWRITEBYTECODE=1
n=${1:-15}; shift; only=${1:-.}
ENGINES=${ENGINES:-tawcroot}
line() { name=$1; native=$2; guest=$3; echo $name | grep -qE "$only" || return 0; set --; for e in $ENGINES; do set -- "$@" --next $D/$e -r $R -b /dev:/dev -b /proc:/proc -- $guest; done; $D/bench $n $name $native "$@"; }
line true "$N $R/usr/bin/true" "/usr/bin/true"
line find "$N $R/usr/bin/find $R/usr -newer $R/etc/passwd -name x" "/usr/bin/find /usr -newer /etc/passwd -name x"
line ls_lR "$N $R/usr/bin/ls -lR $R/usr/lib/python3.13" "/usr/bin/ls -lR /usr/lib/python3.13"
line git_status "$N $R/usr/bin/git -C $R/root/repo status --short" "/usr/bin/git -C /root/repo status --short"
line git_status_1_thread "$N $R/usr/bin/git -c core.preloadIndex=false -C $R/root/repo status --short" "/usr/bin/git -c core.preloadIndex=false -C /root/repo status --short"
line tar "$N $R/usr/bin/tar -cf /dev/null -C $R/usr/lib/python3.13 --checkpoint=0 ." "/usr/bin/tar -cf /dev/null -C /usr/lib/python3.13 --checkpoint=0 ."
line python "/system/bin/env PYTHONHOME=$R/usr $N $R/usr/bin/python3.13 -c pass" "/usr/bin/python3.13 -c pass"
line python_imports "/system/bin/env PYTHONHOME=$R/usr $N $R/usr/bin/python3.13 $R/root/imports.py" "/usr/bin/python3.13 /root/imports.py"
line sh_50_programs "$N $R/usr/bin/bash $R/root/loop_native.sh" "/usr/bin/bash /root/loop.sh"
