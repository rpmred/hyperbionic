"""Replay a seeded mutation stream under both file dispatch modes on the device."""

import hashlib
import json
import os
import subprocess as sp
import sys
import tempfile
from pathlib import Path

# Run each replay in an independent directory. Require stable identities within
# one run, but never compare the inode numbers of different copies.
REPLAY = r"""
import ctypes, json, os, random, stat, struct, sys
libc = ctypes.CDLL(None,use_errno=True)
libc.statx.restype = ctypes.c_int
from pathlib import Path
rng = random.Random(int(sys.argv[1]))
for directory in ("a", "b"):
    os.makedirs(directory+"/sub")
    Path(directory+"/sub/value").write_text(directory)
    Path(directory+"/plain").write_text(directory*3)
os.link("a/plain", "b/hard")
os.symlink("a", "active")
os.symlink("active/sub/value", "alias")
os.symlink("cycle", "cycle")
os.symlink("no-such", "dangling")
long = "x"*255
Path(long).write_text("long")
paths = ["active", "active/sub/value", "active/../alias", "active/./sub",
         "active/missing", "active/sub/value/", "alias", "cycle", "dangling",
         "a/plain", "b/hard", "b/sub/../plain", "missing/../a", "a/plain/x",
         long, long+"x", ".", "./", "reserved", "a/../active/plain"]
def metadata(st):
    return [st.st_mode, st.st_uid, st.st_gid, st.st_nlink,
            st.st_size if not stat.S_ISDIR(st.st_mode) else None]
def ask(op,path):
    if op==0: return metadata(os.stat(path))
    if op==1: return metadata(os.lstat(path))
    if op==2: return os.readlink(path)
    if op==3: return sorted(os.listdir(path))
    if op==4: return os.access(path, os.R_OK)
    if op==5:
        fd = os.open(path, os.O_RDONLY)
        try:
            st = os.fstat(fd)
            if not os.path.samestat(st, os.stat(path)): raise AssertionError(path)
            return [metadata(st), os.read(fd, 16).hex() if stat.S_ISREG(st.st_mode) else None]
        finally: os.close(fd)
    if op==6:
        dfd = os.open(".", os.O_DIRECTORY)
        try: return metadata(os.stat(path, dir_fd=dfd))
        finally: os.close(dfd)
    if op==7: return os.path.relpath(os.path.realpath(path,strict=True))
    if op==8:
        sx = ctypes.create_string_buffer(256)
        if libc.statx(-100,os.fsencode(path),0,0x7ff,sx):
            raise OSError(ctypes.get_errno(),"statx")
        nlink,uid,gid,mode=struct.unpack_from("<IIIH",sx.raw,16)
        size=struct.unpack_from("<Q",sx.raw,40)[0]
        return [mode,uid,gid,nlink,None if stat.S_ISDIR(mode) else size]
    return metadata(os.stat(os.getcwd()+"/"+path))
for i in range(int(sys.argv[2])):
    if i%31==0:
        os.symlink(rng.choice(["a","b","gone"]), "replacement")
        os.replace("replacement","active")
    if i%53==0:
        os.rename("a","swap")
        os.rename("b","a")
        os.rename("swap","b")
    if i%71==0:
        if os.path.lexists("reserved"): os.unlink("reserved")
        if rng.randrange(2): os.link("a/plain","reserved")
        else: os.symlink("alias","reserved")
    if i%41==0: os.chmod("a/plain",rng.choice([0o400,0o600,0o644]))
    path,op = rng.choice(paths),rng.randrange(10)
    try: answer=ask(op,path)
    except OSError as err: answer=["errno",err.errno]
    print(json.dumps([i,op,path,answer],separators=(",",":")))
"""


def replay(mode, seed, count, trace=None):
    with tempfile.TemporaryDirectory(dir="/work") as root:
        cmd = [sys.executable, "-I", "-c", REPLAY, str(seed), str(count)]
        if trace:
            cmd.insert(0, trace)
        rows = sp.check_output(
            cmd, cwd=root, env=dict(os.environ, HB_PATH_MODE=mode)
        ).splitlines()
        counters = json.loads(rows.pop()) if trace else None
        if len(rows) != count:
            raise RuntimeError("incomplete replay")
        return rows, counters


def compare(seed, size, recorder=None):
    quick, a = replay("profile" if recorder else "normal", seed, size, recorder)
    general, b = replay(
        "profile-general" if recorder else "general", seed, size, recorder
    )
    if recorder and (not a.get("quick") or b.get("quick") or not b.get("handler")):
        raise RuntimeError(("dispatch control inactive", a, b))
    for fast, slow in zip(quick, general, strict=True):
        if fast != slow:
            raise AssertionError((seed, fast, slow))
    result = {
        "seed": seed,
        "checks": size,
        "sha256": hashlib.sha256(b"\n".join(quick)).hexdigest(),
    }
    if recorder:
        result.update(optimized=a, general=b)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir="/work") as tmp:
        tracer = str(Path(tmp) / "calls")
        sp.run(
            ["gcc", "-O2", "-x", "c", "-", "-o", tracer],
            input=sys.argv[1],
            text=True,
            check=True,
        )
        compare(0, 100, tracer)
        for seed in range(1, int(sys.argv[2]) + 1):
            compare(seed, int(sys.argv[3]))
