# slash.sh "<engines>": l1 -> f/, l2 -> l1: what the kernel and each engine say to the same calls
R=$HOME/root; D=$R/slash; rm -rf $D
cat > /tmp/sl.c <<'C'
#define _GNU_SOURCE
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
static const char *e(long r){return r<0?strerrorname_np(errno):"ok";}
int main(int c,char**v){ if(chdir(v[1]))return 1; struct stat s; int r;
 for(int i=0;i<2;i++){
 r=stat("l1",&s); printf("stat l1 %s; ",e(r));
 r=lstat("l1/x",&s); printf("lstat l1/x %s; ",e(r));
 r=stat("l1",&s); printf("stat l1 %s; ",e(r));
 r=open("l1",O_RDONLY); printf("open l1 %s; ",e(r)); if(r>=0)close(r);
 r=open("l1",O_WRONLY|O_CREAT,0600); printf("create l1 %s; ",e(r)); if(r>=0)close(r);
 r=open("l2",O_WRONLY|O_CREAT,0600); printf("create l2 %s\n",e(r)); if(r>=0)close(r);} return 0;}
C
gcc-14 -O2 -static -o $R/work/sl /tmp/sl.c
mkdir $D; echo hi > $D/f; ln -s f/ $D/l1; ln -s l1 $D/l2
echo "kernel:"; $R/work/sl $D
for e in $1; do echo "$e:"; for i in 1 2 3; do $HOME/b/n_$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev -- /work/sl /slash; done; done
