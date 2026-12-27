import re,collections,sys
R={}
for v in sys.argv[1:]:
    t=open(f"{v}.txt",errors="replace").read(); t=re.sub(r"\x1b\[[0-9;]*m|\x1b\]8;;[^\\]*\\","",t)
    names=re.findall(r"^((?:[a-z]\w+(?:: [^\n]*?)?))\s+(yay!|skipping|warning|$)",t,re.M)
    r={}
    # a test is a line that starts with its name; it failed if "oh no" comes before the next name
    pos=[(m.start(),m[1]) for m in re.finditer(r"^([a-z]\w{5,}) +(?=\S)",t,re.M) if "_" in m[1] and not m[1].startswith("warning")]
    for i,(a,n) in enumerate(pos):
        b=pos[i+1][0] if i+1<len(pos) else len(t); u=t[a:b]
        r[n]="FAIL" if "oh no" in u else "skip" if "skipping" in u.split("\n")[0] else "ok" if "yay!" in u else "?"
    R[v]=r; print(v,collections.Counter(r.values()),"exit",re.findall(r"__exit=(\d+)",t)); print("  not ok:",[ (n,x) for n,x in r.items() if x not in("ok","skip")])
k=list(R)
for n in sorted(set().union(*R.values())):
    x=[R[v].get(n) for v in k]
    if len(set(x))>1: print("differs:",n,x)
