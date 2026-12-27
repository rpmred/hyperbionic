# calls.sh "<engines>": kernel calls and time per workload, in the VM
R=$HOME/root; [ -d $R/work ] || { mkdir -p $R/work; cp -r ~/src/fast $R/work/src; (cd $R/work/src && git init -q && git add -A && git -c user.name=t -c user.email=t@t commit -qm t); printf '#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\nint main(void){puts("x");return 0;}\n' > $R/work/h.c; }
declare -A W; W[true]='/bin/true'; W[ls_lR]='ls -lR /work/src >/dev/null'; W[git_status]='cd /work/src && git status -s >/dev/null'; W[find]='find /work/src -type f >/dev/null'; W[tar_c]='tar cf /work/t.tar -C /work src'; W[tar_x]='rm -rf /work/x; mkdir /work/x; tar xf /work/t.tar -C /work/x'; W[python]='python3 -c "import json,http.client,asyncio"'; W[gcc]='gcc -O1 -c /work/h.c -o /work/h.o'
cd $R; for w in true ls_lR git_status find tar_c tar_x python gcc; do for e in $1; do
 c="$HOME/b/$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev -b /sys:/sys"
 best=999999; for i in 1 2 3 4 5 6 7; do a=$(date +%s%N); $c -- /bin/sh -c "${W[$w]}" </dev/null; b=$(date +%s%N); d=$(( (b-a)/10000 )); [ $d -lt $best ] && best=$d; done
 strace -f -c -o /tmp/st -- $c -- /bin/sh -c "${W[$w]}" </dev/null; n=$(awk '$NF=="total"{print $(NF-1)=="total"?$3:$3}' /tmp/st | tail -1)
 printf '%-11s %-8s %8s calls  best %6d.%02d ms\n' $w $e "$(tail -1 /tmp/st | awk '{print $4}')" $((best/100)) $((best%100)); done; done
