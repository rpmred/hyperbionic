"""Cross-check the packaged artifacts, their ABI contract and the local test suite."""

import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tarfile
import unittest
import zipfile

import layout
from build import apk, lib, ndk, tools, TREE, route, catalog, required_elfs
from inputs import ROOT, LOCK, digest, fetch
from elf import check, android, linux


def validate():
    fetch(True)
    reader = ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf"
    sp.run([tools / "apksigner", "verify", apk], check=True)
    sp.run([tools / "zipalign", "-c", "-P", "16", "4", apk], check=True)
    meta = sp.check_output([tools / "aapt2", "dump", "badging", apk], text=True)
    perms = {
        line.split("name='", 1)[1].split("'", 1)[0]
        for line in meta.splitlines()
        if line.startswith("uses-permission: name='")
    }
    expected_perms = {
        "android.permission.FOREGROUND_SERVICE",
        "android.permission.FOREGROUND_SERVICE_SPECIAL_USE",
        "android.permission.INTERNET",
        "android.permission.ACCESS_NETWORK_STATE",
        "android.permission.RECEIVE_BOOT_COMPLETED",
        "android.permission.POST_NOTIFICATIONS",
    }
    check(
        "targetSdkVersion:'37'" in meta
        and "minSdkVersion:'34'" in meta
        and "application-debuggable" not in meta
        and perms == expected_perms,
        f"unexpected package policy: {sorted(perms)}",
    )
    android(lib, reader)
    roots = required_elfs(catalog()[0])
    programs = {}
    closure = linux(TREE, roots, reader, programs)
    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        check(len(names) == len(set(names)), "duplicate APK members")
        manifest = json.loads(z.read("assets/manifest.json"))
        check(manifest["inputs"] == digest(ROOT / "inputs.lock"), "stale lock")
        libs = manifest["libraries"]
        check(
            set(libs)
            == {
                "libanswer.so",
                "libhb.so",
                "libnative.so",
                "libprobe.so",
                "libsqlcli.so",
                "libtawcroot.so",
            },
            "missing or unapproved library",
        )
        check(
            {p for p in names if p.startswith("lib/")}
            == {"lib/arm64-v8a/" + n for n in libs},
            "wrong ABI or unexpected payload",
        )
        for file, expected in libs.items():
            check(
                hashlib.sha256(z.read("lib/arm64-v8a/" + file)).hexdigest()
                == expected
                == digest(lib / file),
                "library mismatch " + file,
            )
        check(libs["libtawcroot.so"] == LOCK["tawcroot"]["arm64"], "component drift")
        jobs, suites = catalog()
        for spec in jobs.values():
            spec["route"] = route(spec)
        check(
            manifest["jobs"] == jobs and manifest["suites"] == suites, "incorrect jobs"
        )
        required = {name: digest(TREE / name) for name in closure}
        check(required == manifest["dependencies"], "dependency provider drift")
        check(required["usr/bin/probe"] == libs["libprobe.so"], "control mismatch")
        with z.open("assets/rootfs.tar.gz") as image:
            check(
                hashlib.file_digest(image, "sha256").hexdigest() == manifest["image"],
                "wrong fixture image",
            )
        seen = set()
        files = {}
        with (
            z.open("assets/rootfs.tar.gz") as image,
            tarfile.open(fileobj=image, mode="r|gz") as archive,
        ):
            for entry in archive:
                check(
                    not entry.name.startswith("/")
                    and ".." not in Path(entry.name).parts
                    and entry.name not in seen
                    and (entry.isfile() or entry.isdir() or entry.issym()),
                    "invalid archive entry " + entry.name,
                )
                seen.add(entry.name)
                files[entry.name] = layout.describe(entry)
                if entry.name in required:
                    check(entry.isfile(), "unexpected link")
                    h = hashlib.sha256()
                    with archive.extractfile(entry) as stream:
                        for chunk in iter(lambda: stream.read(131072), b""):
                            h.update(chunk)
                    check(
                        required.pop(entry.name) == h.hexdigest(), "wrong packaged ELF"
                    )
                if entry.issym():
                    path = TREE / entry.name
                    check(
                        path.is_symlink() and os.readlink(path) == entry.linkname,
                        "link mismatch",
                    )
        check(not required, f"missing packaged dependencies {required}")
        check(
            (TREE.parent / "layout.json").read_bytes()
            == layout.encode(manifest["image"], files, programs),
            "archive index drift",
        )
        check(
            sum(entry[2] for entry in files.values() if entry[0] == "f")
            == manifest["size"],
            "unpacked size drift",
        )
        for path in roots:
            expected = (TREE / path.lstrip("/")).resolve().relative_to(TREE)
            check(layout.resolve(files, path) == str(expected), "archive path " + path)
        check(
            list(files) == sorted(files), "archive order"
        )
    print(
        f"Verified signature, Android manifest, {len(libs)} native artifacts and {len(closure)} Linux objects"
    )


if __name__ == "__main__":
    validate()
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / "tests"), pattern="test_*.py"
    )
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        sys.exit(1)
