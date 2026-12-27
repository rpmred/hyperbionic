import sys,collections,statistics as st
N="list 256|stat, folder fd|open+close, folder fd|open+read+close|fstat|pread|stat, cwd|open+close, cwd|8 forks|8 forks+exec".split("|")
d=collections.OrderedDict()
for l in sys.stdin:
    f=l.split()
    if len(f)!=13: print("?",l.strip()[:200]); continue
    d.setdefault(f[0],[]).append([int(x)/1000 for x in f[3:]])
k=list(d); print("%-24s"%"µs per call (exec: per start)"+"".join("%18s"%x for x in k))
for i,n in enumerate(N):
    q=8 if i>7 else 256
    print("%-24s"%n+"".join("%18.2f"%(st.median(r[i] for r in d[x])/q) for x in k))
print(len(next(iter(d.values()))),"rounds")
