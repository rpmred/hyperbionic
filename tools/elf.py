"""Static checks for the two explicit ABI domains. Never execute an inspected file."""

from functools import lru_cache
import mmap
import os
import re
import struct
import subprocess as sp


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def geometry(data, label):
    check(
        len(data) >= 64 and data[:6] == b"\x7fELF\x02\x01",
        f"{label}: expected little-endian ELF64",
    )
    kind, machine = struct.unpack_from("<HH", data, 16)
    check(kind in (2, 3) and machine == 183, f"{label}: wrong ABI or object type")
    off = struct.unpack_from("<Q", data, 32)[0]
    size, n = struct.unpack_from("<HH", data, 54)
    check(
        size == 56 and 0 < n < 1024 and off + n * size <= len(data),
        f"{label}: invalid program headers",
    )
    loads = []
    for i in range(n):
        p, flags, offset, addr, _, filesz, memsz, align = struct.unpack_from(
            "<IIQQQQQQ", data, off + i * size
        )
        if p != 1:
            continue
        check(
            offset + filesz <= len(data) and filesz <= memsz,
            f"{label}: invalid load range",
        )
        check(
            align >= 16384 and not align & (align - 1) and (offset - addr) % 16384 == 0,
            f"{label}: incompatible 16 KiB alignment",
        )
        check(flags & 3 != 3, f"{label}: executable writable segment")
        if memsz:
            check(
                not loads or addr // 16384 >= loads[-1], f"{label}: 16 KiB load overlap"
            )
            loads.append((addr + memsz + 16383) // 16384)
    check(loads, f"{label}: no load segments")


@lru_cache(maxsize=256)
def inspect(file, reader):
    # Geometry touches the ELF and program headers. Leave the remaining
    # bytes file-backed, including large compiler and runtime text segments.
    with file.open("rb") as stream:
        check(os.fstat(stream.fileno()).st_size > 0, f"{file.name}: empty ELF")
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            geometry(data, file.name)
    info = sp.run(
        [reader, "-lWdV", file],
        capture_output=True,
        check=True,
        text=True,
        env={**os.environ, "LC_ALL": "C"},
    )
    check(not info.stderr, info.stderr)
    text = info.stdout

    def tags(name):
        return re.findall(r"\(" + name + r"\).*?\[(.*?)\]", text)

    deps = tags("NEEDED")
    interp = re.findall(r"Requesting program interpreter: (.*?)\]", text)
    definitions = set(re.findall(r"Rev:.*?Name: (\S+)", text))
    needs = {}
    for section in text.split("Version needs section")[1:]:
        for provider in section.split("File: ")[1:]:
            needs[provider.split()[0]] = set(re.findall(r"Name: (\S+)", provider))
    return (
        deps,
        interp,
        definitions,
        needs,
        tags("SONAME"),
        tags("RUNPATH") + tags("RPATH"),
    )


def android(lib, reader):
    known = {"libc.so", "libm.so", "libdl.so", "liblog.so"}
    for f in lib.glob("*.so"):
        deps, interps, _, _, names, paths = inspect(f, reader)
        check(
            not paths and set(deps) <= known,
            f"{f.name}: private or unavailable direct dependency",
        )
        if f.name in ("libprobe.so", "libtawcroot.so"):
            check(not deps and not interps, f"{f.name}: not static")
        elif f.name in ("libnative.so", "libsqlcli.so"):
            check(interps == ["/system/bin/linker64"], f"{f.name}: wrong interpreter")
        else:
            check(not interps and names == [f.name], f"{f.name}: wrong SONAME")


def linux(tree, entries, reader, programs=None):
    tree = tree.resolve()
    todo = [tree / name.lstrip("/") for name in entries]
    seen = set()
    while todo:
        path = todo.pop().resolve(strict=True)
        check(path.is_relative_to(tree), f"external dependency {path}")
        if path in seen:
            continue
        seen.add(path)
        deps, interps, defs, needs, names, paths = inspect(path, reader)
        check(
            interps in ([], ["/lib/ld-linux-aarch64.so.1"]),
            f"{path.name}: wrong interpreter",
        )
        todo.extend(tree / name[1:] for name in interps)
        dirs = []
        for value in paths:
            for part in value.split(":"):
                check(
                    part.startswith(("$ORIGIN/", "${ORIGIN}/")),
                    f"{path.name}: unsupported lookup path {part}",
                )
                dirs.append(path.parent / part.split("/", 1)[1])
        dirs.extend((tree / "usr/lib/aarch64-linux-gnu", tree / "usr/lib"))
        providers = {}
        for dep in sorted(set(deps) | set(needs)):
            check(
                "/" not in dep and dep not in (".", ".."), f"invalid dependency {dep}"
            )
            target = next(
                ((r / dep).resolve() for r in dirs if (r / dep).is_file()), None
            )
            check(
                target is not None and target.is_relative_to(tree),
                f"{path.name}: unresolved {dep}",
            )
            provider = inspect(target, reader)
            check(provider[4] == [dep], f"{path.name}: unexpected SONAME for {dep}")
            missing = needs.get(dep, set()) - provider[2]
            check(not missing, f"{path.name}: {dep} lacks {sorted(missing)}")
            providers[dep] = str(target.relative_to(tree))
            todo.append(target)
        if programs is not None:
            programs[str(path.relative_to(tree))] = dict(
                interpreter=interps, needed=deps, search=paths, providers=providers
            )
    return sorted(str(p.relative_to(tree)) for p in seen)
