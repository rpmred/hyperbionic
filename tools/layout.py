"""Index the immutable archive. Never answer live filesystem queries from it."""

import json
from collections import deque
from pathlib import PurePosixPath


def order(entries, startup):
    """Emit the launch set with its parents first. Keep stable order within each set."""
    first = set()
    for path in startup:
        first.add(path)
        first.update(str(p) for p in PurePosixPath(path).parents)
    # A tar reader cannot require symlink traversal to extract a child.
    return sorted(entries, key=lambda pair: (pair[0] not in first, pair[0]))


def describe(entry):
    if entry.isdir():
        return ["d", entry.mode & 0o7777]
    if entry.issym():
        return ["l", entry.mode & 0o7777, entry.linkname]
    if entry.isfile():
        return ["f", entry.mode & 0o7777, entry.size]
    raise ValueError(f"unsupported archive member {entry.name}")


def resolve(index, path):
    """Resolve plain guest paths against one archive, including absolute links.

    No permission answers. Missing names and non-directories are distinct.
    Refuse to infer anything about mounted or writable paths at run time.
    """
    if not path.startswith("/") or "\0" in path:
        raise ValueError("expected an absolute guest path")
    pending = deque(path.split("/"))
    prefix = []
    hops = 0
    while pending:
        part = pending.popleft()
        if part in ("", "."):
            continue
        if part == "..":
            if prefix:
                prefix.pop()
            continue
        name = "/".join([*prefix, part])
        entry = index.get(name)
        if entry is None:
            raise FileNotFoundError(name)
        if entry[0] == "l":
            hops += 1
            if hops > 40:
                raise ValueError("too many links")
            target = entry[2]
            if target.startswith("/"):
                prefix.clear()
            pending.extendleft(reversed(target.split("/")))
        else:
            if pending and entry[0] != "d":
                raise NotADirectoryError(name)
            prefix.append(part)
    return "/".join(prefix)


def encode(image, files, programs):
    return json.dumps(
        {"version": 1, "image": image, "files": files, "programs": programs},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
