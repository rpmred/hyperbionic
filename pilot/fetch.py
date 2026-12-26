"""Only fetch content-addressed upstream artifacts. Never execute package scripts."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp

root = Path(__file__).resolve().parents[1]
work = root / ".work"
work.mkdir(exist_ok=True)
lock = json.loads((root / "pilot/inputs.json").read_text())

def fetch(name):
    file = work / name
    if not file.exists():
        temp = file.with_suffix(".part")
        sp.run(["curl", "-fsSL", "--proto", "=https", "--retry", "2",
                "--max-time", "90", "-o", temp, lock[name]["url"]], check=True)
        if sha256(temp.read_bytes()).hexdigest() != lock[name]["sha256"]:
            raise ValueError(f"{name} download changed")
        temp.replace(file)
    if sha256(file.read_bytes()).hexdigest() != lock[name]["sha256"]:
        raise ValueError(f"{file} cache mismatch")
    print("verified", name)

with ThreadPoolExecutor(4) as pool:
    list(pool.map(fetch, lock))
