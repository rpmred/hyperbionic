set -eu
export PATH=/opt/python/bin:/usr/bin:/bin
if [ ! -f /work/projects/node-source/node-v26.15.1/out/Release/build.ninja ]; then
(
set -eu
exec 3>&1 1>&2
export PATH=/opt/python/bin:/usr/bin:/bin
cd /work/projects/node-source
archive=node-v26.15.1.tar.xz
printf '%s  %s\n' d8c56403ffefb6540335541eb03261a3bb107ada6f4f5798b39890f35556e1f7 "$archive" | sha256sum -c -
if [ ! -f .unpacked ]; then
  tar -xJf "$archive" --no-same-owner > unpack.log 2>&1 || { tail -c 850 unpack.log; exit 1; }
  touch .unpacked
fi
cd node-v26.15.1
uname -m
g++ --version | head -1
ninja --version
export CC=gcc CXX=g++
export CFLAGS=-O1 CXXFLAGS=-O1
python3 configure --ninja --v8-disable-temporal-support --without-lief >../configure.log 2>&1 || { tail -c 1050 ../configure.log; exit 1; }
tail -c 350 ../configure.log
ninja -C out/Release -n node >../plan.log 2>&1 || { tail -c 600 ../plan.log; exit 1; }
tail -2 ../plan.log
ninja -C out/Release -t commands node | grep 'g++ ' | head -1 | tail -c 400
echo configured >&3

) > /tmp/node-setup.log 2>&1 || { tail -c 1200 /tmp/node-setup.log >&2; exit 1; }
fi
cd /work/projects/node-source/node-v26.15.1
exec python3 - <<'PY'
from pathlib import Path
import subprocess as sp, signal, sys, os, time, hashlib, json, shutil
release=Path('out/Release')
log=Path('../compile.log')
if shutil.disk_usage('.').free < 6*1024**3:
    raise SystemExit('low storage')
start=time.monotonic()
limit=450 if log.exists() else 85
with log.open('wb') as out:
    p=sp.Popen(['ninja','-C',str(release),'-j3','node'],stdout=out,stderr=sp.STDOUT)
    paused=False
    try: p.wait(timeout=limit)
    except sp.TimeoutExpired:
        paused=True
        p.send_signal(signal.SIGINT)
        p.wait(timeout=65)
lines=log.read_text(errors='replace').splitlines()
finished=[s for s in lines if s.startswith('[') and '/' in s[:20]]
if p.returncode and (not paused or not any('interrupted by user' in line for line in lines)):
    problem=[s for s in lines if 'error:' in s or 'Error' in s or s.startswith('FAILED') or 'Killed' in s]
    print('\n'.join(x[:230] for x in problem[:3]), file=sys.stderr)
    print('\n'.join(lines[-9:])[-630:],file=sys.stderr)
    sys.exit(1)
stats={'phase':'progress' if p.returncode else 'linked','elapsed':round(time.monotonic()-start,2),'steps':len(finished),'last':finished[-1][:180] if finished else '', 'disk_gb':round(shutil.disk_usage('.').free/1e9,2)}
if not p.returncode:
    node=(release/'node').resolve()
    assert node.is_file() and str(node).startswith('/work/projects/node-source/')
    with node.open('rb') as f: stats['sha256']=hashlib.file_digest(f,'sha256').hexdigest()
    stats['size']=node.stat().st_size
    stats['runtime']=json.loads(sp.check_output([str(node),'-p','JSON.stringify([process.version,process.arch,process.platform,process.execPath,process.versions.v8])'],text=True))
    assert stats['runtime'][:3]==['v26.15.1','arm64','linux']
    assert Path(stats['runtime'][3]).samefile(node)
print(json.dumps(stats),file=sys.stderr)
print('stage=ok')
PY
