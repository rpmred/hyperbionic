import sys, collections, statistics as st
d=collections.defaultdict(lambda: collections.defaultdict(list)); out=collections.defaultdict(set)
for l in sys.stdin:
    f=l.split()
    if len(f)<4 or not f[3].isdigit(): print("?",l.strip()); continue
    d[f[0]][f[1]].append((int(f[3])-int(f[2]))/1e6); out[f[0]].add(" ".join(f[4:]))
for w,vs in d.items():
    base=None
    print(w, "" if len(out[w])==1 else "OUTPUT DIFFERS %s"%out[w])
    for v,t in vs.items():
        m=st.median(t); base=base or m
        q=sorted(t); print("  %-26s median %7.0f ms  (%.0f-%.0f, n=%d)  %.2fx"%(v,m,q[0],q[-1],len(t),base/m))
