# Runs inside the guest: ordinary work whose output must not depend on the engine.
set -u; cd /tmp; rm -rf w; mkdir w; cd w; export LC_ALL=C HOME=/tmp/w GIT_AUTHOR_DATE='2026-01-01T00:00:00Z' GIT_COMMITTER_DATE='2026-01-01T00:00:00Z'
say() { echo "== $*"; }
say files; mkdir -p a/b/c; for i in $(seq 40); do echo "line $i" > a/b/f$i; done; ln -s b/f1 a/c1; ln a/b/f2 a/h2; mv a/b/f3 a/b/c/f3; rm a/b/f4; find a | sort | cksum; stat -c '%n %s %h %F' a/c1 a/h2 a/b; cat a/c1; du -s --apparent-size a | cut -f1
say tar; tar cf x.tar -C / usr/share/perl5 etc 2>/dev/null; tar tf x.tar | sort | cksum; mkdir t; tar xf x.tar -C t; (cd t; find . -type f | sort | xargs cksum | cksum); gzip -k x.tar; gunzip -c x.tar.gz | cksum
say git; git init -q r 2>/dev/null; cd r; git config user.name t; git config user.email t@example.com; cp -r /usr/lib/python3.12/json /usr/lib/python3.12/email .; git add -A; git commit -qm one; git rev-parse HEAD; echo x >> json/tool.py; git status --short; git stash -q; git status --short; git stash pop -q; git diff --stat | cat; git gc -q; git fsck 2>&1 | tail -1; cd ..
say python; python3 - <<'P'
import subprocess, threading, multiprocessing, os, signal, tempfile, hashlib, sys
print(sum(int(subprocess.run(["sh","-c",f"exit {i}"]).returncode) for i in range(20)))
r=[]; t=[threading.Thread(target=lambda i=i: r.append(subprocess.check_output(["echo",str(i)]))) for i in range(12)]
[x.start() for x in t]; [x.join() for x in t]; print(sorted(r)==sorted(f"{i}\n".encode() for i in range(12)))
p=subprocess.Popen(["sleep","30"]); p.send_signal(signal.SIGTERM); print(p.wait())
pid=os.fork()
if pid==0: os._exit(7)
print(os.waitpid(pid,0)[1]>>8)
try: subprocess.run(["/no/such/program"])
except FileNotFoundError as e: print(e)
print(os.readlink("/proc/self/exe"), sys.argv, os.path.exists("/proc/self/maps"))
print(subprocess.run(["sh","-c","kill -9 $$"]).returncode, subprocess.run("true | false | cat",shell=True).returncode)
P
say compile; mkdir c; cd c; for i in $(seq 12); do printf '#include <stdio.h>\nint f%d(int x){return x*%d;}\n' $i $i > f$i.c; done
{ echo '#define _GNU_SOURCE'; echo '#include <stdio.h>'; echo '#include <dlfcn.h>'; echo '#include <pthread.h>'; for i in $(seq 12); do echo "int f$i(int);"; done; echo 'static void*th(void*a){return a;} int main(void){int s=0;pthread_t t;void*r;for(int i=0;i<200;i++){pthread_create(&t,0,th,&s);pthread_join(t,&r);}'; for i in $(seq 12); do echo "s+=f$i($i);"; done; printf '%s\n' 'printf("%d %d %d\n",s,dlopen("libm.so.6",RTLD_NOW)!=0,dlsym(RTLD_DEFAULT,"puts")!=0);return s%100;}'; } > main.c
gcc -O2 -c main.c && for i in $(seq 12); do gcc -O2 -c f$i.c & done; wait; gcc -o prog *.o -ldl; ./prog; echo "status $?"; gcc -static -o sprog *.o 2>/dev/null; ./sprog >/dev/null; echo "static $?"; gcc bad.c 2>&1 | head -1; cd ..
say shell; for i in $(seq 60); do sh -c "exit $((i%3))"; echo $?; done | sort | uniq -c; seq 1000 | xargs -P 6 -n 20 echo | wc -w; (sleep 0.1; echo late) & wait; perl -e 'print "perl ", 6*7, "\n"; system("sh","-c","exit 3"); print $?>>8, "\n"'; env -i /usr/bin/env | sort; script() { trap 'echo caught' USR1; kill -USR1 $$; }; sh -c 'trap "echo caught" USR1; kill -USR1 $$; echo after'
cd /; rm -rf /tmp/w
