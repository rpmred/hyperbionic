"""Audit the fixed pilot APK's ARM64 fixture. No guest program runs on the build host."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import zipfile


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def inspect(path, readelf):
    info = subprocess.run([readelf, "-hlWdV", path], capture_output=True, text=True, check=True)
    require(not info.stderr, f"{path} {info.stderr}")
    text = info.stdout
    require(re.search(r"Machine:\s+AArch64\b", text) and re.search(r"Class:\s+ELF64", text)
            and "little endian" in text, f"wrong ABI {path.name}")
    require("(RUNPATH)" not in text and "(RPATH)" not in text, f"unexpected search path {path.name}")
    deps = re.findall(r"\(NEEDED\).*?\[(.*?)\]", text)
    interp = re.findall(r"Requesting program interpreter: (.*?)\]", text)
    definitions = set(re.findall(r"Rev:.*?Name: (\S+)", text))
    needs = {}
    for block in text.split("Version needs section")[1:]:
        for provider in block.split("File: ")[1:]:
            needs[provider.split()[0]] = set(re.findall(r"Name: (\S+)", provider))
    return deps, interp, definitions, needs


def audit(apk, readelf):
    with zipfile.ZipFile(apk) as package:
        archive = package.read("assets/rootfs.tar")
        direct = package.read("lib/arm64-v8a/libhbprobe.so")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar, tempfile.TemporaryDirectory() as tmp:
        require(tar.extractfile("usr/bin/probe").read() == direct, "mismatched probe bytes")
        for link, dest in [("lib", "usr/lib"), ("usr/lib/ld-linux-aarch64.so.1",
                                                "aarch64-linux-gnu/ld-linux-aarch64.so.1")]:
            item = tar.getmember(link)
            require(item.issym() and item.linkname == dest, f"incorrect link {link}")
        queue = ["usr/bin/" + name for name in ("probe", "readgo", "hello", "tcc")]
        providers = {}
        requirements = []
        seen = set()
        while queue:
            filename = queue.pop()
            if filename in seen:
                continue
            seen.add(filename)
            item = tar.getmember(filename)
            require(item.isfile(), f"expected regular file {filename}")
            obj = Path(tmp) / Path(filename).name
            obj.write_bytes(tar.extractfile(item).read())
            deps, interp, definitions, needs = inspect(obj, readelf)
            if filename.startswith("usr/bin/"):
                require(item.mode & 0o111, f"missing execute permission {filename}")
                if obj.name in ("probe", "readgo"):
                    require(not deps and not interp, f"expected static executable {filename}")
                else:
                    require(interp == ["/lib/ld-linux-aarch64.so.1"], f"unexpected loader {filename}")
            else:
                providers[obj.name] = definitions
            for dep in deps + [Path(path).name for path in interp]:
                require(re.fullmatch(r"[a-zA-Z0-9_+-][a-zA-Z0-9_.+-]*", dep), f"bad library {dep}")
                queue.append("usr/lib/aarch64-linux-gnu/" + dep)
            requirements.append((filename, needs))
        for filename, needs in requirements:
            for name, versions in needs.items():
                missing = versions - providers.get(name, set())
                require(not missing, f"{filename} requires {name} versions {sorted(missing)}")
    print("verified", len(seen), "ARM64 objects, loader links, version nodes and shared probe")
    for label, blob in (("probe", direct), ("rootfs", archive)):
        print(label, hashlib.sha256(blob).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--readelf", default="llvm-readelf")
    args = parser.parse_args()
    audit(args.apk, args.readelf)
