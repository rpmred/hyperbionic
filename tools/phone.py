"""Install and measure only the locally signed app on an explicitly selected phone."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import statistics
import subprocess as sp
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APK = ROOT / ".build/hyperbionic.apk"
PACKAGE = "dev.hyperbionic.lab"
PREFIX = "INSTRUMENTATION_STATUS: record="
CASES = {"walk":"files=256", "tree":"children=8", "cpu":"cpu=132744266"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(text):
    lines = text.strip().splitlines()
    require(lines[-2:] == ["INSTRUMENTATION_RESULT: failures=0", "INSTRUMENTATION_CODE: -1"],
            "incomplete run or functional failure")
    data = [json.loads(s[len(PREFIX):]) for s in lines if s.startswith(PREFIX)]
    require(len(data)>1,"missing output")
    head,*rows = data
    require(head["target"] == 37 and head["uid"] % 100000 >= 10000 and head["sdk"] >= 34,
            "wrong app identity or Android SDK")
    for row in rows:
        require(row["ok"] is True and row["ns"]>0 and row["error"]==row["cleanup"]==0 and
                row["uid"]==head["uid"] and row["pid"]!=head["pid"],"invalid job record")
    return head,rows


def summary(samples):
    return statistics.median(samples),sorted(samples)[(95*len(samples)-1)//100]


def compare(ref, candidate):
    if any(100*b>110*a for a,b in zip(ref,candidate)):
        return "FAIL"
    if any(100*b>108*a for a,b in zip(ref,candidate)):
        return "WITHIN CAP"
    return "TARGET"


def performance(header,rows):
    count=header["pairs"]
    suite=header["suite"]
    require(suite in ("direct","linux") and 30<=count<=100,"need 30–100 physical phone pairs")
    expected = [("baseline.setup",-2),(suite+".setup",-2)]
    expected += [(p+"."+op,i) for op in CASES for i in range(-1,count)
                 for p in (("baseline",suite) if i%2==0 else (suite,"baseline"))]
    require([(r["case"],r["pair"]) for r in rows]==expected,"incorrect timing order or sample count")
    for r in rows:
        path,op=r["case"].split(".")
        require(r["thermal"]==0,"thermal status changed, inspect separately")
        require(r["route"]=={"baseline":0,"direct":1,"linux":2}[path] and r["out"]==CASES.get(op,"files=256")
                and not any(r[k] for k in ("cancel","timeout","signal","exit","stdoutTruncated","stderrTruncated"))
                and not r["err"],"invalid timed command")
    stats={}
    for op in CASES:
        ref,candidate=[summary([r["ns"] for r in rows if r["pair"]>=0 and r["case"]==p+"."+op])
                       for p in ("baseline",suite)]
        stats[op]={"direct_ns":ref, "candidate_ns":candidate,"status":compare(ref,candidate),
                   "overhead_pct":[(b/a-1)*100 for a,b in zip(ref,candidate)]}
    return stats


def report(path):
    head,rows=parse(path.read_text())
    print(path,head["suite"],head["model"])
    if not head["pairs"]:
        for r in rows:
            print(f'  {r["case"]:<22} {r["ns"]/1e6:9.1f} ms  {r["out"][:100]}')
        return 0
    stats=performance(head,rows)
    for name,s in stats.items():
        print(f'  {name:<6} {s["status"]:<10}', *(f"{label} {a/1e6:.2f} → {b/1e6:.2f} ms ({change:+.2f}%)"
            for label,a,b,change in zip(("median","p95"),s["direct_ns"],s["candidate_ns"],s["overhead_pct"])))
    return int(any(s["status"]=="FAIL" for s in stats.values()))


def device(args):
    def adb(*command):
        return sp.check_output(["adb","-s",args.serial,*command],text=True).strip()
    require(re.fullmatch(r"[a-zA-Z0-9._:-]+",args.serial) and not args.serial.startswith("emulator-"),
            "select a physical phone")
    for prop in ("ro.kernel.qemu","ro.boot.qemu"):
        require(adb("shell","getprop",prop)!="1","emulated target excluded")
    require("arm64-v8a" in adb("shell","getprop","ro.product.cpu.abilist"),"need ARM64")
    with zipfile.ZipFile(APK) as z:
        manifest=json.loads(z.read("assets/manifest.json"))
    if args.cmd=="qualify":
        commands=[("smoke",0),("reopen",0),("faults",0),("crash",0),("recovery",0),("projects",0),("saved",0),("direct",args.pairs),("linux",args.pairs)]
    else:
        require(args.suite in manifest["jobs"] or args.suite in manifest["suites"] or
                (args.pairs and args.suite in ("direct","linux")),"unknown suite or job")
        commands=[(args.suite,args.pairs)]
    if not args.no_install:
        print(adb("install","--no-incremental","-r",str(APK)),flush=True)
    with APK.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    app=adb("shell","pm","path",PACKAGE).removeprefix("package:")
    require(re.fullmatch(r"/data/app/[\w./=~+-]+/base.apk",app) and
            adb("shell","sha256sum",app).split()[0]==digest,"installed package differs from build")
    result=ROOT/"results"/datetime.datetime.now(datetime.timezone.utc).strftime("phone-%Y%m%d-%H%M%SZ")
    result.mkdir()
    print(result,flush=True)
    info={"apk":digest,"image":manifest["image"],"fingerprint":adb("shell","getprop","ro.build.fingerprint"),
          "pageSize":int(adb("shell","getconf","PAGE_SIZE")),"kernel":adb("shell","uname","-r"),
          "app":PACKAGE,"commands":commands}
    (result/"device.json").write_text(json.dumps(info,indent=2)+"\n")
    status=0
    for suite,count in commands:
        log=result/(suite+".txt")
        print("Running",suite,flush=True)
        with log.open("w") as out:
            sp.run(["adb","-s",args.serial,"shell","am","instrument","-w","-e","suite",suite,
                    "-e","pairs",str(count),PACKAGE+"/.Runner"],stdout=out,check=True)
        try:
            head,rows=parse(log.read_text())
            require(head["image"]==manifest["image"] and head["fingerprint"]==info["fingerprint"]
                    and head["suite"]==suite and head["pairs"]==count,"run provenance mismatch")
            if not count:
                require([r["case"] for r in rows]==manifest["suites"].get(suite,[suite]),"missing job")
            status=max(status,report(log))
        except (ValueError, KeyError) as e:
            print(log,e,file=sys.stderr)
            for line in log.read_text().splitlines():
                if '"ok":false' in line or "exception" in line: print(line,file=sys.stderr)
            status=2
    return status


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="cmd",required=True)
    for name in ("run","qualify"):
        sub=commands.add_parser(name)
        sub.add_argument("--serial",required=True)
        sub.add_argument("--no-install",action="store_true")
        sub.add_argument("--pairs",type=int,default=30 if name=="qualify" else 0)
        if name=="run": sub.add_argument("suite")
    commands.add_parser("report").add_argument("log",type=Path,nargs="+")
    args=parser.parse_args()
    if args.cmd=="report": return max(report(p) for p in args.log)
    if args.pairs or args.cmd=="qualify": require(30<=args.pairs<=100,"need 30 to 100 pairs")
    return device(args)


if __name__=="__main__":
    try: sys.exit(main())
    except (ValueError,KeyError,OSError,sp.CalledProcessError) as exc:
        print(exc,file=sys.stderr)
        sys.exit(2)
