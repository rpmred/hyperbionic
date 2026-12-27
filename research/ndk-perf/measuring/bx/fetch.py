import sys, subprocess, os, hashlib
from concurrent.futures import ThreadPoolExecutor
index, out, names = sys.argv[1], sys.argv[2], sys.argv[3:]
found = {}
for block in open(index, encoding="utf-8").read().split("\n\n"):
    f = dict(l.split(": ", 1) for l in block.split("\n") if ": " in l and not l.startswith(" "))
    if f.get("Package") in names: found[f["Package"]] = (f, block)
missing = set(names) - set(found)
if missing: print("missing", missing)
def get(item):
    f, _ = item
    path = os.path.join(out, os.path.basename(f["Filename"]))
    if not os.path.exists(path):
        subprocess.run(["curl", "-fsSL", "https://deb.debian.org/debian/" + f["Filename"], "-o", path], check=True)
    assert hashlib.sha256(open(path, "rb").read()).hexdigest() == f["SHA256"], path
    return path
with ThreadPoolExecutor(6) as pool: paths = list(pool.map(get, found.values()))
with open(os.path.join(out, "status"), "w") as s:
    for f, block in found.values(): s.write(block.replace("Package:", "Package:", 1) .replace("\nVersion:", "\nStatus: install ok installed\nVersion:", 1) + "\n\n")
print(len(paths), "packages")
