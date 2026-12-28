# The pinned source experiment has its own lab image. This touches only
# Workbench's second, private extraction of that image.
set -eu
export PATH=/opt/python/bin:/usr/bin:/bin
cd /work/projects/node-source
archive=node-v26.15.1.tar.xz
printf '%s  %s\n' d8c56403ffefb6540335541eb03261a3bb107ada6f4f5798b39890f35556e1f7 "$archive" | sha256sum -c -
if [ ! -f .unpacked ]; then
  tar -xJf "$archive" --no-same-owner
  touch .unpacked
fi
cd node-v26.15.1
if [ ! -f out/Release/build.ninja ]; then
  CC=gcc CXX=g++ CFLAGS=-O1 CXXFLAGS=-O1 python3 configure --ninja --v8-disable-temporal-support --without-lief
fi
cd out/Release
# GCC 14.2 fails always_inline at -O1 on this translation unit.
python3 - <<'PY'
from pathlib import Path
path = Path("obj/deps/ada/ada.ninja")
src = path.read_text()
old, new = "cflags_cc = -O1 ", "cflags_cc = -O2 "
if src.count(old) == 1:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(src.replace(old,new))
    tmp.replace(path)
elif src.count(new) != 1:
    raise RuntimeError("unrecognized Ada compiler flags")
PY
ninja -v obj/deps/ada/ada.ada.o
sha256sum obj/deps/ada/ada.ada.o
