"""Build the offline fixture image from locked data archives, without package scripts."""

import gzip
import json
from pathlib import Path
import shutil
import subprocess as sp
import tarfile
import zipfile
from projects import projects
import layout
import preload
from inputs import CACHE, LOCK, ROOT, digest

OUT = ROOT / ".build"
TREE = OUT / "linux"
ASSETS = OUT / "assets"
SQL = OUT / "sqlite"


CLASHES = OUT / "clashes"
# Of no use to a program. What else a package has in usr/share it needs to run.
DOCUMENTATION = ("doc", "doc-base", "man", "info", "locale", "lintian", "bug")


def members(path):
    """The names of a package's files."""
    with sp.Popen(["bsdtar", "-xOf", path, "data.tar.*"], stdout=sp.PIPE) as unpack:
        out = sp.run(
            ["bsdtar", "-tf", "-"], stdin=unpack.stdout, stdout=sp.PIPE, check=True
        ).stdout.decode()
        if unpack.wait():
            raise ValueError(f"{path} listing failed")
    return [n for n in out.splitlines() if n.startswith("./usr/") and n[-1] != "/"]


def clashes(paths):
    """Keep aside the files whose names differ from another's only in case. A Mac's
    disk usually has room for one of them. Linux has both in some header directories."""
    shutil.rmtree(CLASHES, ignore_errors=True)
    CLASHES.mkdir()
    names = {}
    for path in paths:
        for name in members(path):
            if not name.startswith(tuple("./usr/share/" + d for d in DOCUMENTATION)):
                names.setdefault(name.lower(), {})[name] = path
    kept = {}
    for group in names.values():
        if len(group) < 2:
            continue
        for name, path in sorted(group.items()):
            with sp.Popen(
                ["bsdtar", "-xOf", path, "data.tar.*"], stdout=sp.PIPE
            ) as unpack:
                data = sp.run(
                    ["bsdtar", "-xOf", "-", name],
                    stdin=unpack.stdout,
                    stdout=sp.PIPE,
                    check=True,
                ).stdout
                unpack.wait()
            file = f"{len(kept):03}"
            (CLASHES / file).write_bytes(data)
            kept[name[2:]] = file
    (CLASHES / "names.json").write_text(json.dumps(kept, indent=2))


def deb(path):
    with sp.Popen(["bsdtar", "-xOf", path, "data.tar.*"], stdout=sp.PIPE) as unpack:
        sp.run(
            [
                "bsdtar",
                "-xf",
                "-",
                "-C",
                TREE,
                *["--exclude=./usr/share/" + name for name in DOCUMENTATION],
                "--exclude",
                "./usr/lib/debug",
                "./usr",
            ],
            stdin=unpack.stdout,
            check=True,
        )
        if unpack.wait():
            raise ValueError(f"{path} extraction failed")


def runtimes():
    opt = TREE / "opt"
    bundles = [
        ("python-linux.tar.gz", "python", []),
    ]
    if preload.PROFILE != "minimal":
        bundles = [
            # bsdtar exclusion patterns otherwise also match any suffix,
            # including the standard library under go/src/go/doc.
            ("go*.tar.gz", "go", ["^go/test", "^go/doc"]),
            ("node*.xz", "node", []),
            *bundles,
        ]
    for pattern, directory, exclude in bundles:
        dst = opt / directory
        dst.mkdir(parents=True)
        archive = next(CACHE / n for n in LOCK["artifacts"] if Path(n).match(pattern))
        sp.run(
            [
                "bsdtar",
                "-xf",
                archive,
                "-C",
                dst,
                "--strip-components",
                "1",
                *["--exclude=" + name for name in exclude],
            ],
            check=True,
        )
    with zipfile.ZipFile(
        next(CACHE / n for n in LOCK["artifacts"] if n.endswith(".zip"))
    ) as z:
        for name in ("sqlite3.c", "shell.c", "sqlite3.h", "sqlite3ext.h"):
            (SQL / name).write_bytes(
                z.read(next(p for p in z.namelist() if p.endswith("/" + name)))
            )


def base():
    key = (
        digest(ROOT / "inputs.lock")
        + digest(Path(__file__))
        + digest(Path(preload.__file__))
        + digest(ROOT / "linux/bin/xdg-open")
        + digest(ROOT / "linux/bin/hb-apt")
        + digest(ROOT / "linux/bin/hb-host")
        + preload.PROFILE
    )
    stamp = OUT / "base.id"
    if stamp.exists() and stamp.read_text() == key and TREE.is_dir() and SQL.is_dir():
        return
    stamp.unlink(missing_ok=True)
    shutil.rmtree(TREE, ignore_errors=True)
    for name in (
        "usr/lib",
        "usr/bin",
        "usr/sbin",
        "tmp",
        "work",
        "etc",
        "root",
        "dev",
        "proc",
        "sys",
        "var/lib/hyperbionic",
        "var/cache/hb-apt",
    ):
        (TREE / name).mkdir(parents=True, exist_ok=True)
    SQL.mkdir(exist_ok=True)
    debs = [CACHE / name for name in LOCK["artifacts"] if name.endswith(".deb") and name not in preload.OMIT]
    clashes(debs)
    for path in debs:
        deb(path)
    runtimes()
    for name in ("bin", "lib", "sbin"):
        (TREE / name).symlink_to("usr/" + name)
    # Mostly what the packages' installers would do.
    symlinks = {
        "sh": "dash",
        "awk": "mawk",
        "which": "which.debianutils",
        "python3": "../../opt/python/bin/python3",
    }
    if preload.PROFILE != "minimal":
        symlinks.update(
            {
                "cc": "gcc",
                "c89": "c89-gcc",
                "c99": "c99-gcc",
                "g++": "g++-14",
                "c++": "g++",
                "yacc": "bison.yacc",
                "automake": "automake-1.17",
                "aclocal": "aclocal-1.17",
                "node": "../../opt/node/bin/node",
                "npm": "../../opt/node/bin/npm",
                "npx": "../../opt/node/bin/npx",
                "go": "../../opt/go/bin/go",
                "gofmt": "../../opt/go/bin/gofmt",
            }
        )
    for name, target in symlinks.items():
        link = TREE / "usr/bin" / name
        if not link.is_symlink():
            link.symlink_to(target)
        link.resolve(strict=True)
    # Where Debian's packages of Python programs, such as meson, have their modules.
    (TREE / "usr/lib/python3/dist-packages").mkdir(parents=True, exist_ok=True)
    site = next(TREE.glob("opt/python/lib/python3.*/site-packages"))
    (site / "debian.pth").write_text("/usr/lib/python3/dist-packages\n")
    preload.install(TREE, site)
    (TREE / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n")
    (TREE / "etc/group").write_text("root:x:0:\n")
    (TREE / "etc/hosts").write_text("127.0.0.1 localhost\n::1 localhost\n")
    (TREE / "etc/nsswitch.conf").write_text("hosts: files dns\n")
    (TREE / "etc/fixture").write_text("hyperbionic\n")
    # Android refuses apps hard links, which git would otherwise make and remove for
    # every object. Emulating those takes longer than the rest of a commit.
    (TREE / "etc/gitconfig").write_text("[core]\n\tcreateObject = rename\n")
    stamp.write_text(key)


def pack(programs):
    ASSETS.mkdir(exist_ok=True)
    inputs = ROOT / "tests/workloads"
    control = OUT / "lib/arm64-v8a/libprobe.so"
    key = (
        (OUT / "base.id").read_text()
        + digest(Path(layout.__file__))
        + json.dumps(programs, sort_keys=True)
        + digest(control)
        + "".join(
            str(p.relative_to(inputs)) + digest(p)
            for p in sorted(inputs.rglob("*"))
            if p.is_file()
        )
    )
    for name, src, _ in projects():
        key += name + "".join(
            str(p.relative_to(src)) + digest(p)
            for p in sorted(src.rglob("*"))
            if p.is_file()
        )
    stamp = OUT / "image.id"
    image = ASSETS / "rootfs.tar.gz"
    index = OUT / "layout.json"
    if (
        stamp.exists()
        and image.exists()
        and index.exists()
        and stamp.read_text() == key + digest(image) + digest(index)
    ):
        return
    stamp.unlink(missing_ok=True)
    shutil.rmtree(TREE / "work/tests", ignore_errors=True)
    shutil.copytree(inputs, TREE / "work/tests")
    shutil.rmtree(TREE / "work/sqlite", ignore_errors=True)
    shutil.rmtree(TREE / "work/projects", ignore_errors=True)
    if preload.PROFILE != "minimal":
        shutil.copytree(SQL, TREE / "work/sqlite", dirs_exist_ok=True)
        for name, src, _ in projects():
            shutil.copytree(src, TREE / "work/projects" / name)

    # Dereference hard links only. Android's system tar cannot create hard links in app data.
    files = {}

    def normalize(info):
        if info.islnk():
            raise ValueError(f"hardlink in image {info.name}")
        info.mtime = info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.pax_headers = {}
        files[info.name] = layout.describe(info)
        return info

    with (
        image.open("wb") as file,
        gzip.GzipFile(
            filename="", fileobj=file, mode="wb", mtime=0, compresslevel=1
        ) as gz,
        tarfile.open(fileobj=gz, mode="w|") as archive,
    ):
        aside = json.loads((CLASHES / "names.json").read_text())
        lower = {name.lower() for name in aside}
        entries = [(str(p.relative_to(TREE)), p) for p in sorted(TREE.rglob("*"))]
        entries = [e for e in entries if e[0].lower() not in lower]
        entries += [(name, CLASHES / file) for name, file in aside.items()]
        for name, path in sorted(entries, key=lambda pair: pair[0]):
            archive.inodes.clear()
            archive.add(path, arcname=name, recursive=False, filter=normalize)
    image_hash = digest(image)
    index.write_bytes(layout.encode(image_hash, files, programs))
    stamp.write_text(key + image_hash + digest(index))


if __name__ == "__main__":
    base()
