"""Alternate the same reader code with and without a recognized executable section."""

import hashlib
import json
import os
import resource
import struct
import subprocess as sp
import sys
import time
from pathlib import Path

expected = "go=1.27.5 reads=1024 child=42"
paths = ("./control", "./subject")


def control(data):
    # This copy differs only in the ELF section annotation. PT_LOAD flags,
    # code, program headers, entry point and every instruction stay identical.
    if data[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", data, 18)[0] != 183:
        raise ValueError("expected arm64 ELF")
    off = struct.unpack_from("<Q", data, 40)[0]
    size, n = struct.unpack_from("<HH", data, 58)
    if size != 64 or off + size * n > len(data):
        raise ValueError("invalid sections")
    (site,) = [
        i
        for i in range(off, off + n * size, size)
        if struct.unpack_from("<I", data, i + 4)[0] == 1 and data[i + 8] & 4
    ]
    begin, length = struct.unpack_from("<QQ", data, site + 24)
    if off + n * size > begin or begin + length > len(data) or not length:
        raise ValueError("overlapping or truncated section")
    copy = bytearray(data)
    copy[site + 8] ^= 4
    return copy


def prepare():
    data = Path("reader").read_bytes()
    out = []
    for path, body in zip(paths, [control(data), data], strict=True):
        f = Path(path)
        f.unlink(missing_ok=True)
        f.write_bytes(body)
        f.chmod(0o700)
        for _ in range(3):
            run(path)
        lines = sp.check_output(["/tmp/calls", path], text=True).splitlines()
        trace = json.loads(lines[-1])
        if lines[0] != expected or trace["exit"] or trace["tasks"] < 2:
            raise ValueError("invalid trace")
        out.append([hashlib.sha256(body).hexdigest(), trace["sigsys"]])
    return out


def run(path):
    if sp.check_output([path], text=True).strip() != expected:
        raise ValueError("bad output")


def usage():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return (
        r.ru_utime + r.ru_stime,
        time.monotonic(),
        time.clock_gettime(time.CLOCK_BOOTTIME),
    )


def compare(order):
    result = []
    for i in range(16):
        pair = [None, None]
        for j in (0, 1):
            arm = (i & 1) ^ j ^ order
            start = usage()
            run(paths[arm])
            pair[arm] = [round(1e6 * (a - b)) for a, b in zip(usage(), start)]
        result.append(pair)
    return result


def standard_library():
    os.environ.update(GOROOT="/opt/go", CGO_ENABLED="0", GOCACHE="/work/profile-go")
    original = Path("/opt/go/bin/go")
    data = original.read_bytes()
    output = sp.check_output([original, "list", "std"])
    packages = output.splitlines()
    if len(packages) < 250 or not {b"os", b"net/http", b"runtime"}.issubset(packages):
        raise ValueError("incomplete standard library")
    copies = ["./list-control", "./list-subject"]

    def scan(path):
        start = usage()
        result = sp.check_output([path, "list", "std"])
        elapsed = [round(1e6 * (a - b)) for a, b in zip(usage(), start)]
        if result != output:
            raise ValueError("changed package listing")
        return elapsed

    for path, body in zip(copies, [control(data), data], strict=True):
        f = Path(path)
        f.unlink(missing_ok=True)
        f.write_bytes(body)
        f.chmod(0o700)
        for _ in range(3):
            scan(path)
    samples = []
    for i in range(12):
        pair = [None, None]
        for j in (0, 1):
            arm = (i & 1) ^ j
            pair[arm] = scan(copies[arm])
        samples.append(pair)
    return {
        "tool": hashlib.sha256(data).hexdigest(),
        "hash": hashlib.sha256(output).hexdigest(),
        "packages": len(packages),
        "pairs": samples,
    }


if __name__ == "__main__":
    os.chdir("/work/stack")
    os.environ["GOMAXPROCS"] = "2"
    arg = sys.argv[1]
    if arg == "stdlib":
        result = standard_library()
    else:
        result = prepare() if arg == "prepare" else compare(int(arg))
    print(json.dumps({arg: result}, separators=(",", ":")))
