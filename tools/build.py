import os
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import zipfile

from inputs import ROOT, LOCK, digest, fetch
from image import OUT, TREE, ASSETS, base, pack
import preload

sys.path.insert(0, str(ROOT / "tests"))
from catalog import catalog as fixtures, ELF_ROOTS
from projects import projects
import elf
from phone import PACKAGE, BESIDE

MINIMAL_ELF_ROOTS = [
    "/usr/bin/probe",
    "/usr/bin/hello",
    "/bin/sh",
    *[
        "/usr/bin/" + name
        for name in """bash awk sed grep find xargs diff cmp tar gzip bzip2 xz zstd patch
        file git rg curl openssl sqlite3 ps getopt flock ls cp mv rm mkdir ln cat install
        sort env uname tr head tail getconf iconv""".split()
    ],
    "/opt/python/bin/python3",
    "/usr/lib/aarch64-linux-gnu/libsqlite3.so.0",
    *[
        "/opt/python/lib/python3.15/lib-dynload/"
        + name
        + ".cpython-315-aarch64-linux-gnu.so"
        for name in ("_sqlite3", "_multiprocessing", "_posixshmem")
    ],
]

MINIMAL_DROP_JOBS = frozenset(
    {
        "node.version",
        "go.version",
        "node",
        "python.wheel",
        "go.std",
        "go.pure",
        "go.cgo",
        "sqlite.clean",
        "sqlite.incremental",
        "sqlite.reopen",
        "go.reopen",
        "cgo.reopen",
        "tools.autotools",
        "tools.cmake",
        "tools.meson",
        "tools.git",
    }
)

cfg = LOCK["toolchain"]
sdk = Path(os.environ.get("ANDROID_HOME", Path.home() / "Library/Android/sdk"))
ndk = Path(os.environ.get("ANDROID_NDK_HOME", sdk / "ndk" / cfg["ndk"]))
tools = sdk / "build-tools" / cfg["buildTools"]
jar = sdk / "platforms" / ("android-" + str(cfg["sdk"])) / "android.jar"
lib = OUT / "lib/arm64-v8a"
apk = OUT / "hyperbionic.apk"


def catalog():
    jobs, suites = fixtures()
    if preload.PROFILE == "minimal":
        jobs = {k: v for k, v in jobs.items() if k not in MINIMAL_DROP_JOBS}
        suites = {
            k: [j for j in v if j not in MINIMAL_DROP_JOBS]
            for k, v in suites.items()
        }
        suites = {k: v for k, v in suites.items() if v}
        return jobs, suites
    for name, src, project in projects():
        project["env"] = [
            "LANG=C",
            "LC_ALL=C",
            "TMPDIR=/tmp",
            "PATH=/opt/node/bin:/opt/go/bin:/opt/python/bin:/usr/bin:/bin",
            "HOME=/root",
        ]
        jobs["project." + name] = project
    return jobs, suites


def required_elfs(jobs):
    roots = MINIMAL_ELF_ROOTS if preload.PROFILE == "minimal" else ELF_ROOTS
    return sorted(
        set(roots) | {path for j in jobs.values() for path in j.get("requires", [])}
    )


def route(spec):
    entry = spec["argv"][0]
    abi = spec["abi"]
    if spec.get("control"):
        if abi != "static" or entry != "libprobe.so":
            raise ValueError("invalid control")
        return 0
    if abi == "linux":
        if not entry.startswith("/") or ".." in Path(entry).parts:
            raise ValueError("linux path")
        if spec.get("generated"):
            if not entry.startswith("/work/"):
                raise ValueError("generated output outside workspace")
        elif not (TREE / entry[1:]).resolve(strict=True).is_relative_to(TREE):
            raise ValueError("outside workspace")
        return 2
    if (
        abi not in ("android", "static")
        or spec.get("generated")
        or spec.get("requires_linux")
        or (abi == "static") != (entry == "libprobe.so")
        or entry not in ("libnative.so", "libsqlcli.so", "libprobe.so")
    ):
        raise ValueError("unsupported ABI")
    for item in [entry, *spec.get("plugins", [])]:
        if "/" in item or not (lib / item).is_file() or item == "libtawcroot.so":
            raise ValueError("unapproved direct artifact " + item)
    return 1


def manifest():
    jobs, suites = catalog()
    for spec in jobs.values():
        spec["route"] = route(spec)
    reader = ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf"
    elf.android(lib, reader)
    image = ASSETS / "rootfs.tar.gz"
    index = json.loads((OUT / "layout.json").read_bytes())
    if index["image"] != digest(image):
        raise ValueError("stale archive index")
    deps = index["programs"]
    total = sum(f[2] for f in index["files"].values() if f[0] == "f")
    info = dict(
        format=1,
        size=total,
        dependencies={f: digest(TREE / f) for f in deps},
        target=cfg["sdk"],
        minimum=cfg["minimum"],
        architecture="arm64-v8a",
        image=index["image"],
        inputs=digest(ROOT / "inputs.lock"),
        jobs=jobs,
        suites=suites,
        libraries={p.name: digest(p) for p in sorted(lib.glob("*.so"))},
    )
    if set(info["libraries"]) != {
        "libtawcroot.so",
        "libprobe.so",
        "libhb.so",
        "libnative.so",
        "libsqlcli.so",
        "libanswer.so",
    }:
        raise ValueError("unexpected native payload")
    if info["libraries"]["libtawcroot.so"] != LOCK["tawcroot"]["arm64"]:
        raise ValueError("upstream component output differs from locked binary")
    if info["libraries"]["libprobe.so"] != digest(TREE / "usr/bin/probe"):
        raise ValueError("probe mismatch")
    (ASSETS / "manifest.json").write_text(
        json.dumps(info, sort_keys=True, indent=2) + "\n"
    )


def package(
    out=OUT, source=ROOT / "app", test_java=ROOT / "tests/android", app=None,
    *, payload=("rootfs.tar.gz", "manifest.json"),
):
    lib = out / "lib/arm64-v8a"
    assets = out / "assets"
    apk = out / "hyperbionic.apk"
    classes = out / "classes"
    shutil.rmtree(classes, ignore_errors=True)
    classes.mkdir()
    run = lambda *args: sp.run(args, check=True)
    run(
        "javac",
        "--release",
        "11",
        "-classpath",
        jar,
        "-d",
        classes,
        *sorted((source / "src").rglob("*.java")),
        *sorted(test_java.glob("*.java")),
    )
    run(
        tools / "d8",
        "--min-api",
        str(cfg["minimum"]),
        "--lib",
        jar,
        "--output",
        out,
        *sorted(classes.rglob("*.class")),
    )
    base_apk = out / "base.apk"
    description = source / "AndroidManifest.xml"
    if app:
        text = description.read_text()
        description = out / "AndroidManifest.xml"
        text = text.replace(f'="{PACKAGE}"', f'="{app}"')
        text = text.replace(f'="{PACKAGE}.work"', f'="{app}.work"')
        description.write_text(text)
    run(
        tools / "aapt2",
        "link",
        "-I",
        jar,
        "--manifest",
        description,
        "-o",
        base_apk,
    )
    with zipfile.ZipFile(base_apk, "a", compression=zipfile.ZIP_STORED) as z:
        for path in [
            out / "classes.dex",
            *(assets / name for name in payload),
            *sorted(lib.glob("*.so")),
        ]:
            info = zipfile.ZipInfo(str(path.relative_to(out)), (2026, 1, 1, 0, 0, 0))
            info.external_attr = (0o100755 if path.suffix == ".so" else 0o100644) << 16
            with path.open("rb") as stream, z.open(info, "w") as member:
                shutil.copyfileobj(stream, member, length=1024 * 1024)
    run(tools / "zipalign", "-f", "-P", "16", "4", base_apk, out / "aligned.apk")
    key = ROOT / ".cache/research.jks"
    if not key.exists():
        run(
            "keytool",
            "-genkeypair",
            "-keystore",
            key,
            "-alias",
            "local",
            "-keyalg",
            "RSA",
            "-keysize",
            "3072",
            "-validity",
            "3650",
            "-storepass",
            "localonly",
            "-keypass",
            "localonly",
            "-dname",
            "CN=Private research",
        )
    run(
        tools / "apksigner",
        "sign",
        "--ks",
        key,
        "--ks-pass",
        "pass:localonly",
        "--out",
        apk,
        out / "aligned.apk",
    )
    run(tools / "apksigner", "verify", apk)
    run(tools / "zipalign", "-c", "-P", "16", "4", apk)
    print(apk, digest(apk))


def beside():
    """The app as last built, under another name, so that installing it replaces nothing."""
    out = OUT / "beside"
    out.mkdir(exist_ok=True)
    for name in ("lib", "assets"):
        (out / name).unlink(missing_ok=True)
        (out / name).symlink_to(OUT / name)
    package(out, app=BESIDE)


if __name__ == "__main__":
    os.chdir(ROOT)
    if sys.argv[1:] == ["--beside"]:
        beside()
        sys.exit()
    os.environ["ANDROID_NDK_HOME"] = str(ndk)
    fetch(True)
    OUT.mkdir(exist_ok=True)
    base()
    sp.run(["bash", "tools/native.sh"], check=True)
    shutil.copy2(lib / "libprobe.so", TREE / "usr/bin/probe")
    providers = {}
    reader = ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf"
    elf.linux(TREE, required_elfs(catalog()[0]), reader, providers)
    pack(providers)
    manifest()
    package()
