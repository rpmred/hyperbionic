"""Discover explicit build-time inputs. The app accepts job IDs only."""

import json
from pathlib import Path
import re
from inputs import ROOT

PROJECTS = ROOT / "projects"


def projects(root=PROJECTS):
    for entry in sorted(root.glob("*/project.json")):
        name = entry.parent.name
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", name):
            raise ValueError(f"{name}: invalid project ID")
        spec = json.loads(entry.read_text())
        if (
            not isinstance(spec, dict)
            or set(spec) - {"argv", "requires", "expect", "timeout", "abi"}
            or spec.get("abi") != "linux"
        ):
            raise ValueError(f"{name}: unsupported project fields or ABI")
        if (
            not isinstance(spec.get("expect"), str)
            or type(spec.get("timeout", 30000)) is not int
            or not 1 <= spec.get("timeout", 30000) <= 600000
        ):
            raise ValueError(f"{name}: require expected output and valid timeout")
        for field in ("argv", "requires"):
            seq = spec.get(field)
            if (
                not isinstance(seq, list)
                or not 1 <= len(seq) <= 64
                or not all(
                    isinstance(s, str)
                    and "\0" not in s
                    and "@DATA@" not in s
                    and "@LIB@" not in s
                    for s in seq
                )
            ):
                raise ValueError(f"{name}: invalid {field}")
        for path in spec["requires"]:
            if (
                not path.startswith("/")
                or path.startswith("//")
                or ".." in Path(path).parts
                or str(Path(path)) != path
                or path == "/"
            ):
                raise ValueError(f"{name}: invalid dependency path")
        if spec["argv"][0] not in spec["requires"]:
            raise ValueError(f"{name}: entry must be declared")
        src = entry.parent / "src"
        if (
            entry.is_symlink()
            or entry.parent.is_symlink()
            or src.is_symlink()
            or not src.is_dir()
        ):
            raise ValueError(f"{name}: invalid source directory")
        for file in src.rglob("*"):
            if file.is_symlink() or not (file.is_dir() or file.is_file()):
                raise ValueError(f"{name}: source must be a regular file or directory")
        yield name, src, spec
