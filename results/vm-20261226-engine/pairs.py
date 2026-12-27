#!/usr/bin/env python3
# Paired real-build timings: chroot (no engine) vs engine(s). usage: rb.py PAIRS jobs engines...
import subprocess,sys,os,time,shutil,statistics as st
R='/srv/full/rootfs'
JOBS={
 'lua':('lua.tgz','cd lua-5.4.7 && make -s linux >/dev/null'),
 'zlib':('zlib.tgz','cd zlib-1.3.1 && ./configure >/dev/null && make -s >/dev/null'),
 'hello-conf':('hello.tgz','cd hello-2.12.1 && ./configure >/dev/null 2>&1'),
 'cjson-cmake':('cjson.tgz','cd cJSON-1.7.18 && cmake -GNinja -S . -B b >/dev/null && ninja -C b >/dev/null'),
 'fmt':('fmt.tgz','cd fmt-11.0.2 && cmake -GNinja -DFMT_TEST=OFF -S . -B b >/dev/null && ninja -C b >/dev/null'),
 'sqlite':('sqlite.zip','cd sqlite-amalgamation-3470200 && gcc -O2 -c sqlite3.c'),
 'gostd':(None,'mkdir -p g && cd g && printf "package main\\nimport \\"fmt\\"\\nfunc main(){fmt.Println(1)}\\n" >m.go && GOCACHE=$PWD/c HOME=/root GOROOT=/usr/lib/go-1.24 go build m.go'),
 'gitstatus':(None,'git -C /src/repo status >/dev/null'),
 'git-add':(None,'cp -r /src/repo r && cd r && rm -rf .git && git init -q . && git add . && git -c user.name=a -c user.email=a@b commit -qm x'),
 'g-cp':(None,'cp -r /src/repo r'),
 'g-init':(None,'for i in 1 2 3 4 5 6 7 8; do git init -q r$i; done'),
 'g-add':('PRE:cp -r /src/repo r && cd r && rm -rf .git && git init -q .','cd r && git add .'),
 'g-commit':('PRE:cp -r /src/repo r && cd r && rm -rf .git && git init -q . && git add .','cd r && git -c user.name=a -c user.email=a@b commit -qm x'),
 'g-rm':('PRE:cp -r /src/repo r','rm -rf r'),
 'sh200':(None,'i=0; while [ $i -lt 200 ]; do /bin/true; i=$((i+1)); done'),
 'mkdir200':(None,'i=0; while [ $i -lt 200 ]; do mkdir d$i; i=$((i+1)); done'),
 'pyimport':(None,'python3 -c "import json,http.client,email,ssl,asyncio"'),
 'cc1':('lua.tgz','cd lua-5.4.7/src && for f in lapi lvm lgc lstrlib; do gcc -O2 -c $f.c; done'),
}
W='w'+os.environ.get('CPU','')
pairs=int(sys.argv[1]); jobs=sys.argv[2].split(','); engs=[]
os.makedirs('/srv/eng',exist_ok=True)
for e in sys.argv[3:]:
    d='/srv/eng/'+os.path.basename(e)
    if not os.path.exists(d) or os.path.getmtime(d)<os.path.getmtime(e): shutil.copy2(e,d+'.%d'%os.getpid()); os.rename(d+'.%d'%os.getpid(),d)
    engs.append(d)
if 'CPU' in os.environ: os.sched_setaffinity(0,{int(os.environ['CPU'])})
E=['chroot']+engs
def prep(j):
    w=R+'/src/'+W; shutil.rmtree(w,ignore_errors=True); os.makedirs(w)
    a=JOBS[j][0]
    if a and a.startswith('PRE:'): subprocess.check_call(['/usr/sbin/chroot',R,'/bin/sh','-c','cd /src/'+W+' && '+a[4:]],env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/root'}); return
    if a:
        if a.endswith('zip'): subprocess.check_call(['python3','-m','zipfile','-e',f'{R}/src/{a}',w])
        else: subprocess.check_call(['tar','xzf',f'{R}/src/{a}','-C',w])
def run(j,e):
    prep(j)
    sh='cd /src/'+W+' && '+JOBS[j][1]
    env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/root','LC_ALL':'C'}
    if e=='chroot': cmd=['/usr/sbin/chroot',R,'/bin/sh','-c',sh]
    else: cmd=[e,'-r',R,'-b','/dev:/dev','-b','/proc:/proc','--','/bin/sh','-c',sh]
    t=time.perf_counter(); r=subprocess.run(cmd,env=env,stderr=subprocess.PIPE); d=time.perf_counter()-t
    if r.returncode: print(j,e,'rc',r.returncode,r.stderr[-400:].decode(errors='replace')); 
    return d*1000 if r.returncode==0 else None
for j in jobs:
    T={e:[] for e in E}
    for i in range(pairs):
        for e in (E if i%2==0 else E[::-1]):
            T[e].append(run(j,e))
    if any(None in v for v in T.values()): continue
    q=lambda v: sorted(v)[(95*len(v)-1)//100]
    c,cq=st.median(T['chroot']),q(T['chroot'])
    print(f'{j:12s} n={pairs} chroot {c:8.1f} / {cq:8.1f} ms  '+'  '.join(f'{os.path.basename(e)} {st.median(T[e]):8.1f} ({100*(st.median(T[e])/c-1):+6.1f}%) / {q(T[e]):8.1f} ({100*(q(T[e])/cq-1):+6.1f}%)' for e in engs),flush=True)
    import json; open('/var/tmp/rb-%s.json'%j,'w').write(json.dumps(T))
