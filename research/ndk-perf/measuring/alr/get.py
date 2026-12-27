import gzip, hashlib, re, subprocess, sys, os
base="http://ports.ubuntu.com/ubuntu-ports/"
idx, debs, status = sys.argv[1:4]
pk={}
for suite in ("noble","noble-updates"):
    for comp in ("main",):
        f=f"{idx}/{suite}-{comp}.gz"
        if not os.path.exists(f):
            subprocess.check_call(["curl","-fsSL","-o",f,f"{base}dists/{suite}/{comp}/binary-arm64/Packages.gz"])
        for para in gzip.open(f,"rt").read().split("\n\n"):
            d=dict(re.findall(r"^([A-Za-z0-9-]+): (.*)$",para,re.M))
            if "Package" in d: pk[d["Package"]]=d
prov={}
for d in pk.values():
    for p in d.get("Provides","").split(","):
        p=p.strip().split(" ")[0]
        if p: prov.setdefault(p,d["Package"])
have=set(re.findall(r"^Package: (.*)$",open(status).read(),re.M))
todo=sys.argv[4:]; want={}
while todo:
    n=todo.pop()
    n=n if n in pk else prov.get(n)
    if not n or n in want or n in have: continue
    want[n]=pk[n]
    for dep in (pk[n].get("Depends","")+","+pk[n].get("Pre-Depends","")).split(","):
        alts=[a.strip().split(" ")[0].split(":")[0] for a in dep.split("|") if a.strip()]
        if not alts or any(a in have or a in want for a in alts): continue
        todo.append(alts[0])
urls=[]
for n,d in want.items():
    f=f"{debs}/{os.path.basename(d['Filename'])}"
    if not os.path.exists(f): urls+=["-o",f,base+d["Filename"]]
if urls: subprocess.check_call(["curl","-fsSL","--parallel"]+urls)
for n,d in want.items():
    f=f"{debs}/{os.path.basename(d['Filename'])}"
    assert hashlib.sha256(open(f,"rb").read()).hexdigest()==d["SHA256"], f
print(len(want), sum(int(d["Size"]) for d in want.values())//1000000,"MB")
