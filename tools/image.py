"""Build the offline fixture image from locked data archives, without package scripts."""

import gzip
from pathlib import Path
import shutil
import subprocess as sp
import tarfile
import zipfile
from projects import projects
from inputs import CACHE, LOCK, ROOT, digest

OUT = ROOT / ".build"
TREE = OUT / "linux"
ASSETS = OUT / "assets"
SQL = OUT / "sqlite"


def deb(path):
    with sp.Popen(["bsdtar", "-xOf", path, "data.tar.*"], stdout=sp.PIPE) as unpack:
        sp.run(
            [
                "bsdtar",
                "-xf",
                "-",
                "-C",
                TREE,
                "--exclude",
                "./usr/share",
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
    for pattern, directory, exclude in [
        ("go*.tar.gz", "go", ["test", "doc"]),
        ("node*.xz", "node", []),
        ("python-linux.tar.gz", "python", []),
    ]:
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
                *["--exclude=*/" + name for name in exclude],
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
    key = digest(ROOT / "inputs.lock") + digest(Path(__file__))
    stamp = OUT / "base.id"
    if stamp.exists() and stamp.read_text() == key and TREE.is_dir() and SQL.is_dir():
        return
    stamp.unlink(missing_ok=True)
    shutil.rmtree(TREE, ignore_errors=True)
    for name in ("usr/lib", "usr/bin", "tmp", "work", "etc", "root", "dev", "proc"):
        (TREE / name).mkdir(parents=True, exist_ok=True)
    SQL.mkdir(exist_ok=True)
    for name in LOCK["artifacts"]:
        if name.endswith(".deb"):
            deb(CACHE / name)
    runtimes()
    for name in ("bin", "lib"):
        (TREE / name).symlink_to("usr/" + name)
    for name, target in {
        "sh": "dash",
        "gcc": "aarch64-linux-gnu-gcc-14",
        "cc": "gcc",
        "as": "aarch64-linux-gnu-as",
        "ld": "aarch64-linux-gnu-ld",
        "ar": "aarch64-linux-gnu-ar",
        "nm": "aarch64-linux-gnu-nm",
    }.items():
        link = TREE / "usr/bin" / name
        if not link.is_symlink():
            link.symlink_to(target)
    (TREE / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n")
    (TREE / "etc/group").write_text("root:x:0:\n")
    (TREE / "etc/hosts").write_text("127.0.0.1 localhost\n::1 localhost\n")
    (TREE / "etc/fixture").write_text("hyperbionic\n")
    stamp.write_text(key)


def pack():
    ASSETS.mkdir(exist_ok=True)
    inputs = ROOT / "tests/workloads"
    control = OUT / "lib/arm64-v8a/libprobe.so"
    key = (
        (OUT / "base.id").read_text()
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
    if stamp.exists() and image.exists() and stamp.read_text() == key + digest(image):
        return
    stamp.unlink(missing_ok=True)
    shutil.copy2(control, TREE / "usr/bin/probe")
    shutil.rmtree(TREE / "work/tests", ignore_errors=True)
    shutil.copytree(inputs, TREE / "work/tests")
    shutil.copytree(SQL, TREE / "work/sqlite", dirs_exist_ok=True)
    shutil.rmtree(TREE / "work/projects", ignore_errors=True)
    for name, src, _ in projects():
        shutil.copytree(src, TREE / "work/projects" / name)

    # Dereference hard links only. Android's system tar cannot create hard links in app data.
    def normalize(info):
        if info.islnk():
            raise ValueError(f"hardlink in image {info.name}")
        info.mtime = info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.pax_headers = {}
        return info

    with (
        image.open("wb") as file,
        gzip.GzipFile(
            filename="", fileobj=file, mode="wb", mtime=0, compresslevel=1
        ) as gz,
        tarfile.open(fileobj=gz, mode="w|") as archive,
    ):
        for path in sorted(TREE.rglob("*")):
            archive.inodes.clear()
            archive.add(
                path,
                arcname=str(path.relative_to(TREE)),
                recursive=False,
                filter=normalize,
            )
    stamp.write_text(key + digest(image))


if __name__ == "__main__":
    base()
