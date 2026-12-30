"""Install pinned ARM64 tools without running binaries or package lifecycle scripts."""

import json
import os
import re
import shutil
import subprocess as sp
import zipfile
from pathlib import Path
import urllib.parse

from inputs import CACHE, LOCK, ROOT, digest

RUST_PACKAGES = {"rustc.deb", "cargo.deb", "libstd-rust-dev.deb", "libstd-rust-1.85.deb", "libllvm19.deb"}
MINIMAL_OMIT = RUST_PACKAGES | {
    "libz3-4.deb",
    "gcc.deb",
    "gcc-14.deb",
    "gcc-14-aarch64-linux-gnu.deb",
    "gcc-aarch64-linux-gnu.deb",
    "g++-14.deb",
    "g++-14-aarch64-linux-gnu.deb",
    "cpp.deb",
    "cpp-14.deb",
    "cpp-14-aarch64-linux-gnu.deb",
    "cpp-aarch64-linux-gnu.deb",
    "libgcc-14-dev.deb",
    "libstdc++-14-dev.deb",
    "libc6-dev.deb",
    "libc-dev-bin.deb",
    "linux-libc-dev.deb",
    "libcrypt-dev.deb",
    "libsqlite3-dev.deb",
    "libzstd-dev.deb",
    "rpcsvc-proto.deb",
    "binutils.deb",
    "binutils-common.deb",
    "binutils-aarch64-linux-gnu.deb",
    "libbinutils.deb",
    "libctf0.deb",
    "libctf-nobfd0.deb",
    "libgprofng0.deb",
    "libsframe1.deb",
    "libcc1-0.deb",
    "libisl23.deb",
    "libmpfr6.deb",
    "libmpc3.deb",
    "libubsan1.deb",
    "libgomp1.deb",
    "libitm1.deb",
    "libatomic1.deb",
    "tcc.deb",
    "cmake.deb",
    "cmake-data.deb",
    "librhash1.deb",
    "libjsoncpp26.deb",
    "libuv1t64.deb",
    "libarchive13t64.deb",
    "ninja-build.deb",
    "make.deb",
    "meson.deb",
    "bison.deb",
    "flex.deb",
    "m4.deb",
    "autoconf.deb",
    "automake.deb",
    "autotools-dev.deb",
    "libtool.deb",
    "pkgconf.deb",
    "pkgconf-bin.deb",
    "libpkgconf3.deb",
    "gettext.deb",
    "gettext-base.deb",
    "perl.deb",
    "perl-base.deb",
    "perl-modules-5.40.deb",
    "libperl5.40.deb",
    "liberror-perl.deb",
    "libgdbm6t64.deb",
    "libgdbm-compat4t64.deb",
    "libdb5.3t64.deb",
    "git-man.deb",
}
PROFILE = os.environ.get("HB_IMAGE_PROFILE", "full")
if PROFILE not in {"minimal", "compact", "full"}:
    raise ValueError(f"unknown HB_IMAGE_PROFILE {PROFILE}")
OMIT = (
    MINIMAL_OMIT
    if PROFILE == "minimal"
    else RUST_PACKAGES
    if PROFILE == "compact"
    else set()
)

MINIMAL_COMMANDS = (
    "bash",
    "git",
    "rg",
    "curl",
    "openssl",
    "sqlite3",
    "python",
    "python3",
    "pip",
    "pip3",
    "xdg-open",
    "hb-apt",
    "hb-host",
    "apt-get",
    "apt",
    "dpkg",
)

COMMANDS = (
    "bash",
    "git",
    "rg",
    "curl",
    "openssl",
    "sqlite3",
    "gcc",
    "g++",
    "make",
    "cmake",
    "ninja",
    "node",
    "npm",
    "npx",
    "pnpm",
    "tsc",
    "tsserver",
    "python",
    "python3",
    "pip",
    "pip3",
    "pytest",
    "uv",
    "uvx",
    "go",
    "gofmt",
    "rustc",
    "rustdoc",
    "cargo",
    "xdg-open",
    "hb-apt",
    "hb-host",
    "apt-get",
    "apt",
    "dpkg",
)


def wheels(tree, site):
    # Install only the locked pure Python wheels and the static uv executables.
    for name in LOCK["artifacts"]:
        if not name.endswith(".whl"):
            continue
        with zipfile.ZipFile(CACHE / name) as archive:
            for entry in archive.infolist():
                path = Path(entry.filename)
                if path.is_absolute() or ".." in path.parts:
                    raise ValueError(f"unsafe wheel member {path}")
                if entry.is_dir():
                    continue
                executable = path.parts[0].endswith(".data")
                if executable:
                    if not name.startswith("uv-") or path.parts[1:] not in [
                        ("scripts", "uv"),
                        ("scripts", "uvx"),
                    ]:
                        raise ValueError(f"unhandled wheel data {path}")
                    target = tree / "usr/bin" / path.name
                else:
                    target = site / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as src, target.open("xb") as out:
                    shutil.copyfileobj(src, out)
                target.chmod(0o755 if executable else 0o644)


def install(tree, site):
    bins = tree / "usr/bin"
    if PROFILE != "minimal":
        wheels(tree, site)
        for package in ("typescript", "pnpm"):
            folder = tree / "opt" / package
            folder.mkdir()
            sp.run(
                [
                    "bsdtar",
                    "-xf",
                    CACHE / (package + ".tgz"),
                    "-C",
                    folder,
                    "--strip-components",
                    "1",
                    "--exclude=*.exe",
                    "--exclude=*.node",
                ],
                check=True,
            )
        links = {
            "tsc": "typescript/bin/tsc",
            "tsserver": "typescript/bin/tsserver",
            "pnpm": "pnpm/bin/pnpm.cjs",
            "pnpx": "pnpm/bin/pnpx.cjs",
            "python": "python/bin/python3",
            "pip": "python/bin/pip",
            "pip3": "python/bin/pip3",
        }
        pytest = bins / "pytest"
        pytest.write_text('#!/bin/sh\nexec /opt/python/bin/python3 -m pytest "$@"\n')
        pytest.chmod(0o755)
    else:
        links = {
            "python": "python/bin/python3",
            "pip": "python/bin/pip",
            "pip3": "python/bin/pip3",
        }
    for name, target in links.items():
        (bins / name).symlink_to("../../opt/" + target)
    for helper in ("xdg-open", "hb-apt", "hb-host"):
        dst = bins / helper
        shutil.copyfile(ROOT / "linux/bin" / helper, dst)
        dst.chmod(0o755)
    for alias in ("apt-get", "apt", "apt-cache", "dpkg"):
        (bins / alias).symlink_to("hb-apt")
    state_dir = tree / "var/lib/hyperbionic"
    state_dir.mkdir(parents=True, exist_ok=True)
    base_pkgs = {}
    for artifact, spec in LOCK["artifacts"].items():
        if not artifact.endswith(".deb") or artifact in OMIT:
            continue
        fname = urllib.parse.unquote(spec["url"].rsplit("/", 1)[-1])
        parts = fname[:-4].split("_")
        if len(parts) >= 2:
            base_pkgs[parts[0]] = parts[1]
        else:
            base_pkgs[artifact[:-4]] = "base"
    (state_dir / "base-packages.json").write_text(
        json.dumps(base_pkgs, sort_keys=True, indent=2) + "\n"
    )
    certs = tree / "etc/ssl/certs"
    certs.mkdir(parents=True)
    shutil.copyfile(
        site / "pip/_vendor/certifi/cacert.pem", certs / "ca-certificates.crt"
    )
    (certs.parent / "cert.pem").symlink_to("certs/ca-certificates.crt")
    # Keep a versioned on-device inventory. It describes the image at install,
    # never the current contents of a mutable workspace or an overridden PATH.
    inventory = tree / "usr/share/hyperbionic"
    inventory.mkdir()
    if PROFILE != "minimal":
        # node-gyp checks the cache format before using the locked runtime headers.
        node = tree / "opt/node"
        header = (node / "include/node/node_version.h").read_text()
        parts = dict(re.findall(r"^#define NODE_(MAJOR|MINOR|PATCH)_VERSION (\d+)$", header, re.M))
        version = ".".join(parts[k] for k in ("MAJOR", "MINOR", "PATCH"))
        gyp = node / "lib/node_modules/npm/node_modules/node-gyp/package.json"
        seed = inventory / "node-gyp" / version
        seed.mkdir(parents=True)
        (seed / "installVersion").write_text(str(int(json.loads(gyp.read_text())["installVersion"])) + "\n")
        (seed / "include").symlink_to(os.path.relpath(node / "include", seed))
    (inventory / "tools.json").write_text(
        json.dumps(describe(tree), sort_keys=True) + "\n"
    )


def describe(tree):
    files = {}
    commands = MINIMAL_COMMANDS if PROFILE == "minimal" else COMMANDS
    for command in commands:
        if PROFILE == "compact" and command in {"cargo", "rustc", "rustdoc"}:
            continue
        path = (tree / "usr/bin" / command).resolve(strict=True)
        if (
            not path.is_relative_to(tree)
            or not path.is_file()
            or not (path.stat().st_mode & 0o111)
        ):
            raise ValueError(f"invalid tool {command}")
        files[command] = {
            "path": "/" + str(path.relative_to(tree)),
            "sha256": digest(path),
        }
    return {"format": 1, "profile": PROFILE, "commands": files}
