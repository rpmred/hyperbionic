"""Check the signed pilot and reject altered copies of its packaged fixture."""
from io import BytesIO
from pathlib import Path
import os
import tarfile
import tempfile
import unittest
from zipfile import ZipFile

from preflight import audit

ROOT = Path(__file__).resolve().parents[1]
APK = ROOT / ".work/pilot.apk"
SDK = Path(os.environ.get("ANDROID_HOME", Path.home() / "Library/Android/sdk"))
NDK = Path(os.environ.get("ANDROID_NDK_HOME", SDK / "ndk/28.2.13676358"))
READELF = NDK / "toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf"
PROBE = "lib/arm64-v8a/libhbprobe.so"
ARCHIVE = "assets/rootfs.tar"


class Audit(unittest.TestCase):
    def test_signed_build(self):
        audit(APK, READELF)

    def test_reject_bad_inputs(self):
        with ZipFile(APK) as apk:
            direct, root = apk.read(PROBE), apk.read(ARCHIVE)
        with tarfile.open(fileobj=BytesIO(root)) as tar:
            offset = tar.getmember("usr/bin/hello").offset_data
        with tempfile.TemporaryDirectory() as work:
            copy = Path(work) / "fixture.zip"

            def check(probe, data, message):
                with ZipFile(copy, "w") as package:
                    package.writestr(PROBE, probe)
                    package.writestr(ARCHIVE, data)
                with self.assertRaisesRegex((KeyError, ValueError), message):
                    audit(copy, READELF)

            check(direct + b"x", root, "mismatched probe")
            for old, new, message in [(b"libc.so.6", b"libx.so.6", "libx.so.6"),
                                      (b"GLIBC_2.38", b"GLIBC_9.99", "GLIBC_9.99")]:
                start = root.index(old, offset)
                check(direct, root[:start] + new + root[start+len(old):], message)


if __name__ == "__main__":
    unittest.main()
