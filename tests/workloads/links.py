"""Link counts through open files: while links are made, in a child, and in a later session."""

import os
from pathlib import Path
import shutil
import sys

ROOT = Path("/work/links")
FILES, PLAIN = 300, 1000


def count(fd):
    return os.fstat(fd).st_nlink


def opened(name, expected):
    fd = os.open(name, os.O_RDONLY)
    assert count(fd) == os.stat(name).st_nlink == expected, name
    os.close(fd)


def make():
    for i in range(FILES):
        first = os.open(f"a{i}", os.O_CREAT | os.O_RDWR)
        assert count(first) == 1
        os.link(f"a{i}", f"b{i}")
        assert count(first) == 2
        other = os.open(f"b{i}", os.O_RDONLY)
        assert os.path.sameopenfile(first, other) and count(other) == 2
        if i % 3 == 0:
            os.link(f"b{i}", f"c{i}")
            assert count(first) == 3
        if i % 50 == 0:
            child = os.fork()
            if not child:
                os._exit(count(other))
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == count(first)
        os.close(first)
        os.close(other)
    for i in range(PLAIN):
        Path(f"p{i}").touch()


def check():
    for i in range(FILES):
        opened(f"b{i}", 2 + (i % 3 == 0))
        os.unlink(f"a{i}")
        opened(f"b{i}", 1 + (i % 3 == 0))
        os.link(f"b{i}", f"a{i}")
    for i in range(PLAIN):
        opened(f"p{i}", 1)


if sys.argv[1] == "make":
    shutil.rmtree(ROOT, ignore_errors=True)
    ROOT.mkdir()
os.chdir(ROOT)
make() if sys.argv[1] == "make" else check()
print("links=ok")
