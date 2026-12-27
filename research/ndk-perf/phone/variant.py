# variant.py REPO SOURCE OUT PACKAGE: their app from SOURCE under another package name, with the libraries and image that REPO has built
import os, sys, subprocess as sp
from pathlib import Path
repo, source, out, name = sys.argv[1:]
os.chdir(repo); sys.path[:0] = [repo + "/tools", repo + "/tests"]
real = sp.run
def run(args, **k):
    args = list(args)
    if str(args[0]).endswith("aapt2"):
        i = args.index("--manifest") + 1; m = Path(out) / "AndroidManifest.xml"
        m.write_text(Path(args[i]).read_text().replace('android:name=".', 'android:name="dev.hyperbionic.lab.')); args[i] = m
        args += ["--rename-manifest-package", name, "--rename-instrumentation-target-package", name]
    return real(args, **k)
sp.run = run
import build
build.package(Path(out), Path(source) / "app", Path(source) / "tests/android")
