"""Build and install an offline test wheel from the compiled fixture extension."""
import base64
import hashlib
from pathlib import Path
import subprocess
import sys
import zipfile

assert sys.version_info[:3] == (3,15,3)
tag = "cp315-cp315-linux_aarch64"
prefix = "hbext-1.0.dist-info/"
wheel = f"hbext-1.0-{tag}.whl"
members = {
    "hbext.so": Path("hbext.so").read_bytes(),
    prefix + "WHEEL": f"Wheel-Version: 1.0\nGenerator: hb-test\nRoot-Is-Purelib: false\nTag: {tag}\n".encode(),
    prefix + "METADATA": b"Metadata-Version: 2.1\nName: hbext\nVersion: 1.0\n",
}
with zipfile.ZipFile(wheel, "w") as archive:
    lines = []
    for name, data in members.items():
        archive.writestr(name, data)
        sha = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        lines.append(f"{name},sha256={sha},{len(data)}\n")
    archive.writestr(prefix + "RECORD", "".join(lines) + prefix + "RECORD,,\n")
subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps",
                "--force-reinstall", "--disable-pip-version-check", "-qq", wheel], check=True)
