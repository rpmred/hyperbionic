"""Compare two actual compressed images. Positions are uncompressed tar offsets."""

import hashlib
import json
import sys
import tarfile
from pathlib import Path


def scan(path, launch):
    hashes = {}
    last = 0
    with tarfile.open(path, "r|gz") as archive:
        for entry in archive:
            if entry.name in hashes:
                raise ValueError(f"duplicate member {entry.name}")
            if entry.name in launch:
                last = entry.offset_data + entry.size
            data = None
            if entry.isfile():
                data = hashlib.file_digest(
                    archive.extractfile(entry), "sha256"
                ).hexdigest()
            hashes[entry.name] = (
                entry.type.decode(),
                entry.size,
                entry.mode,
                entry.uid,
                entry.gid,
                entry.mtime,
                entry.linkname,
                data,
            )
    if launch - hashes.keys():
        raise ValueError("incomplete image")
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "image": digest,
        "compressed": path.stat().st_size,
        "members": len(hashes),
        "launch": len(launch),
        "last": last,
    }, hashes


def main(old, new, index):
    layout = json.loads(index.read_bytes())
    launch = set(layout["programs"])
    before, a = scan(old, launch)
    after, b = scan(new, launch)
    if after["image"] != layout["image"]:
        raise ValueError("wrong archive index")
    changed = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
    print(json.dumps({"before": before, "after": after, "changed": changed}, indent=2))
    if changed:
        raise ValueError("archive content drift")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
