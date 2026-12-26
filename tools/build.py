import os
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import zipfile

from inputs import ROOT, LOCK, digest, fetch
from image import OUT, TREE, ASSETS, base, pack
sys.path.insert(0,str(ROOT / "tests"))
from catalog import catalog, ELF_ROOTS
import elf

cfg = LOCK["toolchain"]
sdk = Path(os.environ.get("ANDROID_HOME",Path.home()/"Library/Android/sdk"))
ndk = Path(os.environ.get("ANDROID_NDK_HOME",sdk/"ndk"/cfg["ndk"]))
tools = sdk / "build-tools" / cfg["buildTools"]
jar = sdk / "platforms" / ("android-"+str(cfg["sdk"])) / "android.jar"
lib = OUT / "lib/arm64-v8a"
apk = OUT / "hyperbionic.apk"


def route(spec):
    entry = spec["argv"][0]
    abi = spec["abi"]
    if spec.get("control"):
        if abi!="static" or entry!="libprobe.so":
            raise ValueError("invalid control")
        return 0
    if abi=="linux":
        if not entry.startswith("/") or ".." in Path(entry).parts:
            raise ValueError("linux path")
        if spec.get("generated"):
            if not entry.startswith("/work/"):
                raise ValueError("generated output outside workspace")
        elif not (TREE / entry[1:]).resolve(strict=True).is_relative_to(TREE):
            raise ValueError("outside workspace")
        return 2
    if abi not in ("android","static") or spec.get("generated") or spec.get("requires_linux") or (abi=="static") != (entry=="libprobe.so") or entry not in ("libnative.so","libsqlcli.so","libprobe.so"):
        raise ValueError("unsupported ABI")
    for item in [entry,*spec.get("plugins",[])]:
        if "/" in item or not (lib / item).is_file() or item=="libtawcroot.so":
            raise ValueError("unapproved direct artifact "+item)
    return 1


def manifest():
    jobs,suites = catalog()
    for spec in jobs.values():
        spec["route"]=route(spec)
    reader=ndk/"toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf"
    elf.android(lib,reader)
    deps=elf.linux(TREE,ELF_ROOTS,reader)
    image = ASSETS / "rootfs.tar.gz"
    total=sum(p.stat().st_size for p in TREE.rglob("*") if not p.is_symlink() and p.is_file())
    info = dict(format=1,size=total,dependencies={f:digest(TREE/f) for f in deps},target=cfg["sdk"],minimum=cfg["minimum"],architecture="arm64-v8a",
                image=digest(image),inputs=digest(ROOT/"inputs.lock"),jobs=jobs,suites=suites,
                libraries={p.name:digest(p) for p in sorted(lib.glob("*.so"))})
    if set(info["libraries"]) != {"libtawcroot.so","libprobe.so","libhb.so","libnative.so","libsqlcli.so","libanswer.so"}:
        raise ValueError("unexpected native payload")
    if info["libraries"]["libtawcroot.so"]!=LOCK["tawcroot"]["arm64"]:
        raise ValueError("upstream component output differs from locked binary")
    if info["libraries"]["libprobe.so"]!=digest(TREE/"usr/bin/probe"):
        raise ValueError("probe mismatch")
    (ASSETS/"manifest.json").write_text(json.dumps(info,sort_keys=True,indent=2)+"\n")


def package():
    classes=OUT/"classes"
    shutil.rmtree(classes,ignore_errors=True)
    classes.mkdir()
    run=lambda *args: sp.run(args,check=True)
    run("javac","--release","11","-classpath",jar,"-d",classes,*sorted((ROOT/"app/src").rglob("*.java")), *sorted((ROOT/"tests/android").glob("*.java")))
    run(tools/"d8","--min-api",str(cfg["minimum"]),"--lib",jar,"--output",OUT,*sorted(classes.rglob("*.class")))
    base_apk=OUT/"base.apk"
    run(tools/"aapt2","link","-I",jar,"--manifest",ROOT/"app/AndroidManifest.xml","-o",base_apk)
    with zipfile.ZipFile(base_apk,"a",compression=zipfile.ZIP_STORED) as z:
        for path in [OUT/"classes.dex",ASSETS/"rootfs.tar.gz",ASSETS/"manifest.json",*sorted(lib.glob("*.so"))]:
            z.write(path,str(path.relative_to(OUT)))
    run(tools/"zipalign","-f","-P","16","4",base_apk,OUT/"aligned.apk")
    key=ROOT/".cache/research.jks"
    if not key.exists():
        run("keytool","-genkeypair","-keystore",key,"-alias","local","-keyalg","RSA","-keysize","3072",
            "-validity","3650","-storepass","localonly","-keypass","localonly","-dname","CN=Private research")
    run(tools/"apksigner","sign","--ks",key,"--ks-pass","pass:localonly","--out",apk,OUT/"aligned.apk")
    run(tools/"apksigner","verify",apk)
    run(tools/"zipalign","-c","-P","16","4",apk)
    print(apk,digest(apk))


if __name__=="__main__":
    os.chdir(ROOT)
    os.environ["ANDROID_NDK_HOME"]=str(ndk)
    fetch(True)
    OUT.mkdir(exist_ok=True)
    base()
    sp.run(["bash","tools/native.sh"],check=True)
    pack()
    manifest()
    package()
