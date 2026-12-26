"""Filesystem semantics around renames, links, exclusive creation and signals."""
import os
from pathlib import Path
import tempfile

with tempfile.TemporaryDirectory(dir="/work") as d:
    p=Path(d)
    source=p/"name"
    alias=p/"alias"
    source.write_bytes(b"before")
    os.link(source,alias)
    assert os.path.samefile(source,alias) and source.stat().st_nlink==2
    alias.write_bytes(b"after")
    assert source.read_bytes()==b"after"
    (p/"symlink").symlink_to("alias")
    assert (p/"symlink").read_bytes()==b"after"
    with source.open("rb") as fd:
        (p/"new").write_bytes(b"new")
        os.replace(p/"new",source)
        assert not os.path.samefile(source,alias)
        assert fd.read()==b"after" and source.read_bytes()==b"new"
        alias.unlink()
        assert not (p/"symlink").exists()
        fd.seek(0)
        assert fd.read()==b"after"
    try:
        source.open("xb")
        raise AssertionError("exclusive create")
    except FileExistsError:
        pass
print("link rename unlink fd symlink exclusive=ok")
