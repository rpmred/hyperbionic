import sys,statistics as st
d={}
for l in sys.stdin:
    f=l.split()
    if len(f)==10: d.setdefault(f[0],[]).append([float(x) for x in f[1:]])
print(f"{'':8}"+''.join(f"{x:>8}" for x in "opendir listing stat open read close rest closed total".split()))
for k,r in d.items(): print(f"{k:8}"+''.join(f"{st.median(c):8.0f}" for c in zip(*r)))
