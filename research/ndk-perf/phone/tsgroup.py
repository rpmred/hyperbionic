import sys,re,statistics as st
for l in sys.stdin:
    g=re.findall(r'(.)\.\.(.) (\d+)',l)
    if not g: print(l.strip()); continue
    d={}; o=[]
    for a,b,v in g:
        k=a+'..'+b
        if k not in d: d[k]=[]; o.append(k)
        d[k].append(int(v))
    print(l.split('<')[0], '  '.join(f"{k} {st.median(d[k]):.0f}"+(f"x{len(d[k])}" if len(d[k])>1 else '') for k in o),'| sum',sum(int(v) for *_,v in g))
