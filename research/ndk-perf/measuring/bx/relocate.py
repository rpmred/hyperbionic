"""Gives every ELF the loader and RUNPATH that tools/rootfs-elf-fixup.sh gives it."""
import os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
patchelf, root, deploy = sys.argv[1:]
runpath = ":".join(deploy + d for d in ("/usr/lib", "/usr/lib/aarch64-linux-gnu", "/lib", "/lib/aarch64-linux-gnu")) + ":$ORIGIN:$ORIGIN/../lib"
def fix(path):
    run = lambda *a: subprocess.run([patchelf, *a, path], capture_output=True, text=True)
    needed = run("--print-needed")
    if needed.returncode: return 0
    interpreter = run("--print-interpreter").stdout.strip()
    if not interpreter and not needed.stdout.strip(): return 0
    mode = os.stat(path).st_mode; os.chmod(path, mode | 0o200)
    if interpreter: assert run("--set-interpreter", deploy + "/usr/lib/ld-linux-aarch64.so.1").returncode == 0, path
    assert run("--set-rpath", runpath).returncode == 0, path
    return 1
files = []
for d, _, names in os.walk(root):
    for n in names:
        p = os.path.join(d, n)
        if os.path.islink(p) or os.path.basename(p) in ("ld-linux-aarch64.so.1", "libc.so.6"): continue
        with open(p, "rb") as f:
            if f.read(4) == b"\x7fELF": files.append(p)
with ThreadPoolExecutor(8) as pool: print(sum(pool.map(fix, files)), "of", len(files))
