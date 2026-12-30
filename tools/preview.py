"""Package an isolated, locally signed developer preview of the verified build."""

import hashlib
import json
import subprocess as sp
import zipfile

import build
import preload
from inputs import ROOT, digest
from phone import require

PACKAGE = "dev.hyperbionic.preview"
VERSION = "0.1.0-alpha.3"
CODE = 4
OUT = build.OUT / ("preview" if preload.PROFILE == "full" else f"preview-{preload.PROFILE}")
APK = OUT / "hyperbionic.apk"


def check_metadata(apk):
    meta = sp.check_output([build.tools / "aapt2", "dump", "badging", apk], text=True)
    require(
        f"package: name='{PACKAGE}' versionCode='{CODE}' versionName='{VERSION}'"
        in meta
        and "application-debuggable" not in meta,
        "wrong preview metadata",
    )


def verify():
    check_metadata(APK)
    # Use the same verified payload, including the actual classes and tool image.
    with zipfile.ZipFile(build.apk) as source, zipfile.ZipFile(APK) as preview:

        def payload(z):
            paths = [
                p
                for p in z.namelist()
                if p.startswith(("assets/", "lib/")) or p.endswith(".dex")
            ]
            require(len(set(paths)) == len(paths), "duplicate payload")
            result = {}
            for name in paths:
                with z.open(name) as stream:
                    result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
            return result

        require(payload(source) == payload(preview), "preview payload drift")
        spec = json.loads(preview.read("assets/manifest.json"))
    record = {
        "package": PACKAGE,
        "version": VERSION,
        "versionCode": CODE,
        "signing": "local research key",
        "profile": preload.PROFILE,
        "sha256": digest(APK),
        "bytes": APK.stat().st_size,
        "image": spec["image"],
        "unpackedBytes": spec["size"],
        "inputs": spec["inputs"],
        "engine": spec["libraries"]["libtawcroot.so"],
    }
    (OUT / "preview.json").write_text(json.dumps(record, indent=2) + "\n")
    (OUT / "SHA256SUMS").write_text(record["sha256"] + "  hyperbionic.apk\n")


def check_install(apk):
    record = json.loads((apk.parent / "preview.json").read_bytes())
    require(
        record["package"] == PACKAGE
        and record["profile"] == preload.PROFILE
        and record["version"] == VERSION
        and record["versionCode"] == CODE
        and record["sha256"] == digest(apk),
        "preview changed since packaging",
    )
    sp.run([build.tools / "apksigner", "verify", apk], check=True)
    check_metadata(apk)


def check_device(adb, apk):
    remote = sp.check_output(adb + ["shell", "pm", "path", PACKAGE], text=True).strip()
    require(
        remote.startswith("package:")
        and remote.endswith("/base.apk")
        and "\n" not in remote,
        "unexpected installed package",
    )
    installed = sp.check_output(adb + ["shell", "sha256sum", remote[8:]], text=True)
    require(installed.split()[0] == digest(apk), "installed APK differs")


def package():
    OUT.mkdir(exist_ok=True)
    source = OUT / "app"
    source.mkdir(exist_ok=True)
    for link, target in [
        (OUT / "lib", build.OUT / "lib"),
        (OUT / "assets", build.ASSETS),
        (source / "src", ROOT / "app/src"),
    ]:
        link.unlink(missing_ok=True)
        link.symlink_to(target)
    manifest = (ROOT / "app/AndroidManifest.xml").read_text()
    manifest = manifest.replace(
        'android:versionCode="1"', f'android:versionCode="{CODE}"'
    )
    manifest = manifest.replace(
        'android:versionName="0.1"', f'android:versionName="{VERSION}"'
    )
    manifest = manifest.replace(
        'android:label="Hyperbionic"', 'android:label="Hyperbionic Preview"'
    )
    (source / "AndroidManifest.xml").write_text(manifest)
    build.package(OUT, source=source, app=PACKAGE)
    verify()


if __name__ == "__main__":
    package()
