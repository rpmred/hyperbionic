# zt.sh <rounds> "<engines>": time of the scored program, native and under each engine, taking turns
R=$HOME/root; cd $R; rm -f /tmp/zt_*
cat > /tmp/run.c <<'C'
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <fcntl.h>
#include <time.h>
#include <unistd.h>
#include <spawn.h>
#include <sys/wait.h>
extern char **environ;
int main(int c,char**v){struct timespec a,b;int s;pid_t p;posix_spawn_file_actions_t f;posix_spawn_file_actions_init(&f);posix_spawn_file_actions_addopen(&f,1,"/dev/null",O_WRONLY,0);
clock_gettime(CLOCK_MONOTONIC,&a);if(posix_spawn(&p,v[1],&f,0,v+1,environ))return 1;waitpid(p,&s,0);clock_gettime(CLOCK_MONOTONIC,&b);
if(!WIFEXITED(s)||WEXITSTATUS(s))return 2;printf("%.1f\n",(b.tv_sec-a.tv_sec)*1e6+(b.tv_nsec-a.tv_nsec)/1e3);}
C
gcc-14 -O2 -o /tmp/run /tmp/run.c
for r in $(seq 1 $1); do for e in native $2; do for w in "walk wz" tree; do
 if [ $e = native ]; then c="$R/work/zprobe ${w/wz/$R/wz}"; else c="$HOME/b/n_$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev -- /work/zprobe ${w/wz//wz}"; fi
 taskset 2 /tmp/run $c >> "/tmp/zt_${e}_${w%% *}" || echo "failed $e $w"
done; done; done
python3 -I - native $2 <<'P'
import sys,statistics as st
print(f"{'':10}"+"".join(f"{w+' median':>14}{'p95':>9}{'over':>9}" for w in ("walk","tree")))
base={}
for e in sys.argv[1:]:
    o=f"{e:10}"
    for w in ("walk","tree"):
        v=sorted(float(x) for x in open(f"/tmp/zt_{e}_{w}")); m=st.median(v); base.setdefault(w,m)
        o+=f"{m:11.0f} us{v[int(len(v)*.95)]:9.0f}{m-base[w]:+9.0f}"
    print(o)
P
