import sys,statistics as st
d={}
for l in sys.stdin:
    f=l.split()
    if len(f)==14: d.setdefault((f[0],f[1]),[]).append([float(x) for x in f[2:]])
print(f"{'us, 256 files':18}"+"   stat  open  read close  (first pass, second, third)")
for k,r in d.items(): m=[st.median(c) for c in zip(*r)]; print(f"{' '.join(k):16}",' | '.join(' '.join(f'{x:6.0f}' for x in m[i:i+4]) for i in (0,4,8)))
