R=$HOME/root; cd $R; e=$1
perf record -e page-faults -c 1 -d -o /tmp/pf.data -- $HOME/b/$e/tawcroot -r $R -b /proc:/proc -b /dev:/dev -b /sys:/sys -- /work/ex 200 /work/probe child >/dev/null 2>&1
perf script -i /tmp/pf.data -F addr,ip,sym 2>/dev/null > /tmp/pf.txt; wc -l < /tmp/pf.txt
nm -n $HOME/b/$e/tawcroot > /tmp/nm.txt
python3 - <<'P'
import bisect,collections
sy=[]
for l in open('/tmp/nm.txt'):
    p=l.split()
    if len(p)==3: sy.append((int(p[0],16),p[2]))
A=[a for a,_ in sy]
c=collections.Counter(); who=collections.Counter()
for l in open('/tmp/pf.txt'):
    p=l.split()
    if len(p)<2: continue
    try: a=int(p[0],16)
    except: continue
    s=' '.join(p[2:]) if len(p)>2 else '?'
    if 0x2000000000<=a<0x2000800000:
        i=bisect.bisect_right(A,a)-1; page=a>>12
        # symbols within the page
        c[(page,sy[i][1])]+=1
    elif a<0x600000: c[('guest image','')]+=1
    else: c[('other: stack, heap, mmap',s[:40])]+=1
tot=sum(c.values()); print('per start (total/200)')
for k,v in sorted(c.items(),key=lambda x:-x[1])[:70]:
    print(f"{v/200:6.2f} {k}")
P
