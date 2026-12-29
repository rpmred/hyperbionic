"""Build the Android library from the same verified assets as the selected Hyperbionic image."""

import hashlib
import json
import shutil
import subprocess as sp
import zipfile

import build
import preload
from inputs import ROOT, digest
from phone import require

SDK = ROOT / "sdk/android"
OUT = build.OUT / "sdk" / preload.PROFILE
LAB_ONLY = {"BenchmarkService.java", "Runner.java"}
NATIVE = ("libhb.so", "libtawcroot.so")


def package():
    OUT.mkdir(parents=True, exist_ok=True)
    classes = OUT / "classes"
    shutil.rmtree(classes, ignore_errors=True)
    classes.mkdir()
    sources = sorted(
        p for p in (ROOT / "app/src").rglob("*.java") if p.name not in LAB_ONLY
    )
    sp.run(
        ["javac", "--release", "11", "-classpath", build.jar, "-d", classes, *sources],
        check=True,
    )
    with zipfile.ZipFile(OUT / "classes.jar", "w", zipfile.ZIP_DEFLATED) as jar:
        for path in sorted(classes.rglob("*.class")):
            jar.writestr(
                zipfile.ZipInfo(str(path.relative_to(classes))), path.read_bytes()
            )

    runtime = OUT / "hyperbionic.aar"
    image = OUT / "hyperbionic-image.aar"
    with zipfile.ZipFile(build.apk) as verified:
        spec = json.loads(verified.read("assets/manifest.json"))
        with zipfile.ZipFile(runtime, "w") as aar:
            aar.write(SDK / "AndroidManifest.xml", "AndroidManifest.xml")
            aar.write(OUT / "classes.jar", "classes.jar")
            aar.writestr("R.txt", "")
            aar.writestr(
                "proguard.txt",
                "-keep class dev.hyperbionic.lab.RuntimeService { *; }\n",
            )
            for name in NATIVE:
                lib = verified.read(f"lib/arm64-v8a/{name}")
                require(
                    hashlib.sha256(lib).hexdigest() == spec["libraries"][name], name
                )
                aar.writestr(f"jni/arm64-v8a/{name}", lib)

        with zipfile.ZipFile(image, "w") as aar:
            aar.writestr(
                "AndroidManifest.xml", '<manifest package="dev.hyperbionic.image"/>'
            )
            aar.writestr("R.txt", "")
            aar.writestr(
                "assets/hyperbionic/manifest.json",
                verified.read("assets/manifest.json"),
            )
            with (
                verified.open("assets/rootfs.tar.gz") as src,
                aar.open("assets/hyperbionic/rootfs.tar.gz", "w") as dest,
            ):
                shutil.copyfileobj(src, dest, length=1024 * 1024)

    with (
        zipfile.ZipFile(image) as aar,
        aar.open("assets/hyperbionic/rootfs.tar.gz") as src,
    ):
        require(
            hashlib.file_digest(src, "sha256").hexdigest() == spec["image"],
            "image drift",
        )
    (OUT / "SHA256SUMS").write_text(
        "".join(f"{digest(path)}  {path.name}\n" for path in (runtime, image))
    )
    print(runtime, image, sep="\n")


if __name__ == "__main__":
    package()
