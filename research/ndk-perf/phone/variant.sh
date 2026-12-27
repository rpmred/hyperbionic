#!/bin/bash
# variant.sh PACKAGE OUT SUITE[:PAIRS]...: runs suites in a renamed copy of their app; prints failures and a summary
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
p=$1; o=$2; shift 2; mkdir -p $o
for s in "$@"; do n=${s#*:}; [ "$n" = "$s" ] && n=0; f=$o/${s%%:*}.txt
  adb shell am instrument -w -e suite ${s%%:*} -e pairs $n $p/dev.hyperbionic.lab.Runner > $f 2>&1
  python3 -I - "$f" "$s" <<'P'
import json,sys,statistics as st
t=open(sys.argv[1]).read(); r=[json.loads(l.split("record=",1)[1]) for l in t.splitlines() if "record=" in l][1:]
bad=[x for x in r if not x.get("ok")]; end=" ".join(l for l in t.splitlines() if l.startswith("INSTRUMENTATION_") and "STATUS" not in l)
print(f"{sys.argv[2]}: {len(r)} jobs, {len(bad)} failed; {end[:200]}")
for b in bad[:6]: print("  ", json.dumps(b)[:400])
if not r: print(t[:600])
for op in ("walk","tree","cpu"):
    d={}
    for x in r:
        if x.get("pair",-2)>=0 and x["case"].endswith("."+op): d.setdefault(x["case"].split(".")[0],[]).append(x["ns"]/1e6)
    if len(d)==2:
        b=sorted(d.pop("baseline")); (k,c),=d.items(); c=sorted(c); q=(95*len(b)-1)//100
        print("  %-4s %s: median %.2f -> %.2f (%+.2f ms, %+.1f%%), p95 %.2f -> %.2f (%+.1f%%)"%(op,k,st.median(b),st.median(c),st.median(c)-st.median(b),(st.median(c)/st.median(b)-1)*100,b[q],c[q],(c[q]/b[q]-1)*100))
P
done
