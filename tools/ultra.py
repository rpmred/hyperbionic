"""Private developer build. The standard verification APK remains permissionless."""

import base64
import json
import shutil
import subprocess as sp
import sys
import zipfile

import build
from inputs import ROOT, digest
from phone import PREFIX, require

APP = "dev.hyperbionic.ultra"
OUT = build.OUT / "ultra/apk"
PREVIEW = "aea2cb8947cfc3a1d289afc401b146a25184a2c64179f0ad00e8e6d1418ee5b7"


def package():
    source = OUT / "app"
    assets = OUT / "assets"
    lib = OUT / "lib/arm64-v8a"
    for folder in (source, assets, lib):
        folder.mkdir(parents=True, exist_ok=True)
    for link, target in [
        (source / "src", ROOT / "app/src"),
        (assets / "rootfs.tar.gz", build.ASSETS / "rootfs.tar.gz"),
    ]:
        link.unlink(missing_ok=True)
        link.symlink_to(target)
    manifest = (ROOT / "app/AndroidManifest.xml").read_text()
    (source / "AndroidManifest.xml").write_text(
        manifest.replace(
            "<application ",
            '<uses-permission android:name="android.permission.INTERNET"/>\n    <application ',
        ).replace('android:label="Hyperbionic"', 'android:label="Hyperbionic Ultra"')
    )
    spec = json.loads((build.ASSETS / "manifest.json").read_bytes())
    require(spec["image"] == digest(assets / "rootfs.tar.gz"), "stale image")
    for name, sha in spec["libraries"].items():
        item = build.lib / name
        require(digest(item) == sha, name)
        if name == "libtawcroot.so":
            item = build.OUT / "stack/experiment/libtawcroot.so"
            require(digest(item) == PREVIEW, "unverified preview engine")
            spec["libraries"][name] = PREVIEW
        shutil.copyfile(item, lib / name)
    # The offline jobs retain their catalog environment.
    spec["jobs"]["ultra.exec"] = dict(
        spec["jobs"]["linux.setup"],
        env=[
            "PATH=/root/.local/bin:/root/.cargo/bin:/opt/node/bin:/opt/go/bin:/opt/python/bin:/usr/bin:/bin",
            "HOME=/root",
            "TMPDIR=/tmp",
            "GOMAXPROCS=2",
            "GOCACHE=/root/go-cache",
            "LANG=C.UTF-8",
            "TERM=dumb",
            "TZ=UTC",
            "CC=/usr/bin/gcc",
        ],
    )
    (assets / "manifest.json").write_text(json.dumps(spec))
    build.package(OUT, source=source, app=APP)
    verify(spec)


def verify(spec):
    import hashlib

    apk = OUT / "hyperbionic.apk"
    meta = sp.check_output([build.tools / "aapt2", "dump", "badging", apk], text=True)
    require(
        f"package: name='{APP}'" in meta
        and "application-debuggable" not in meta
        and "uses-permission: name='android.permission.INTERNET'" in meta
        and meta.count("uses-permission:") == 1,
        "unexpected developer APK policy",
    )
    with zipfile.ZipFile(apk) as z:
        require(json.loads(z.read("assets/manifest.json")) == spec, "manifest drift")
        for path, sha in [
            ("assets/rootfs.tar.gz", spec["image"]),
            *(
                (f"lib/arm64-v8a/{name}", value)
                for name, value in spec["libraries"].items()
            ),
        ]:
            with z.open(path) as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == sha, path)


def encode(argv):
    require(0 < len(argv) <= 60 and all("\0" not in a for a in argv), "invalid command")
    encoded = base64.urlsafe_b64encode(json.dumps(argv).encode()).decode()
    require(len(encoded) <= 48000, "command too long")
    return encoded


def execute(serial, argv):
    text = sp.check_output(
        [
            "adb",
            "-s",
            serial,
            "shell",
            "am",
            "instrument",
            "-w",
            "-e",
            "suite",
            "ultra.exec",
            "-e",
            "command",
            encode(argv),
            APP + "/dev.hyperbionic.lab.Runner",
        ],
        text=True,
    )
    records = [
        json.loads(line[len(PREFIX) :])
        for line in text.splitlines()
        if line.startswith(PREFIX)
    ]
    if len(records) != 2 or "failure" in records[-1]:
        raise RuntimeError(text)
    head, row = records
    require(
        head["suite"] == row["case"] == "ultra.exec" and row["route"] == 2, "wrong job"
    )
    sys.stdout.write(row["out"])
    sys.stderr.write(row["err"])
    if row["ok"] and text.strip().endswith("INSTRUMENTATION_CODE: -1"):
        return 0
    print(
        "Hyperbionic command failed",
        {
            k: row[k]
            for k in (
                "exit",
                "signal",
                "timeout",
                "cancel",
                "cleanup",
                "error",
                "stdoutTruncated",
                "stderrTruncated",
            )
        },
        file=sys.stderr,
    )
    return row["exit"] if 0 < row["exit"] < 256 else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--package"]:
        package()
    elif len(sys.argv) >= 5 and sys.argv[1] == "--serial" and sys.argv[3] == "--":
        sys.exit(execute(sys.argv[2], sys.argv[4:]))
    else:
        sys.exit("usage: ./hb exec --serial DEVICE -- COMMAND [ARG...]")
