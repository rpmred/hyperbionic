"""Package an offline minimal arm64 GNU/Linux filesystem without running maintainer scripts."""
from pathlib import Path
import shutil
import subprocess as sp
import tarfile

work = Path(".work").resolve()
stage = work / "rootfs"
shutil.rmtree(stage, ignore_errors=True)
for path in ("etc", "tmp", "root", "usr/bin", "usr/lib", "usr/include", "work"):
    (stage / path).mkdir(parents=True, exist_ok=True)
for package in ("libc6", "libc6-dev", "libgcc-s1", "tcc", "hello"):
    raw = sp.check_output(["bsdtar", "-xOf", work / (package + ".deb"), "data.tar.*"])
    sp.run(["bsdtar", "-xf", "-", "-C", stage, "./usr"], input=raw, check=True)
for path in ("usr/share", "usr/include"):
    shutil.rmtree(stage / path, ignore_errors=True)
for name in ("bin", "lib"):
    (stage / name).symlink_to("usr/" + name)
(stage / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n")
(stage / "etc/group").write_text("root:x:0:\n")
(stage / "etc/fixture").write_text("hyperbionic\n")
shutil.copyfile("pilot/fixture/answer.c", stage / "work/answer.c")
for source, dest in [("libhbprobe.so", "probe"), ("readgo", "readgo")]:
    shutil.copyfile(work / source, stage / "usr/bin" / dest)
    (stage / "usr/bin" / dest).chmod(0o755)
def normalize(info):
    info.uname = info.gname = ""
    info.uid = info.gid = info.mtime = 0
    return info
with tarfile.open(work / "assets/rootfs.tar", "w", format=tarfile.PAX_FORMAT) as tar:
    for folder in sorted(stage.iterdir()):
        tar.add(folder, arcname=folder.name, filter=normalize)
