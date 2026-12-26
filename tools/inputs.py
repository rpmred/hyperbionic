"""Populate a content-checked cache. Package installation scripts are never executed."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache/inputs"
LOCK = json.loads((ROOT / "inputs.lock").read_text())


def digest(path, algorithm="sha256"):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, algorithm).hexdigest()


def verify_vendor():
    actual = {
        str(f.relative_to(ROOT)): digest(f)
        for f in (ROOT / "vendor/tawcroot").rglob("*")
        if f.is_file()
    }
    if actual != LOCK["tawcroot"]["files"]:
        raise ValueError("Vendored source differs from inputs.lock")


def fetch(offline):
    verify_vendor()
    CACHE.mkdir(parents=True, exist_ok=True)

    def verify(item):
        name, spec = item
        dest = CACHE / name
        algorithm = spec.get("algorithm", "sha256")
        if not dest.exists() and not offline:
            with tempfile.TemporaryDirectory(dir=CACHE) as directory:
                payload = Path(directory) / "part"
                sp.run(
                    [
                        "curl",
                        "-fsSL",
                        "--proto",
                        "=https",
                        "--retry",
                        "2",
                        "--max-time",
                        "180",
                        spec["url"],
                        "-o",
                        payload,
                    ],
                    check=True,
                )
                if digest(payload, algorithm) != spec["digest"]:
                    raise ValueError(f"{name} download changed")
                Path(payload).replace(dest)

        if not dest.exists() or digest(dest, algorithm) != spec["digest"]:
            raise ValueError(f"Missing or invalid locked input {name}")

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(verify, LOCK["artifacts"].items()))
    print(
        "Verified", len(LOCK["artifacts"]), "artifacts and vendored source", flush=True
    )


if __name__ == "__main__":
    fetch(False)
