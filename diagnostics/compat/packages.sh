#!/bin/sh
set -eu
sha256sum -c /work/hb-pkg.sha
python3 -I - <<'PY'
import json
from pathlib import Path
src = json.loads(Path("/work/pkg-old.json").read_bytes())
dst = json.loads(Path("/var/lib/hyperbionic/installed.json").read_bytes())
assert src == dst
files = [Path(p) for record in dst.values() for p in record["files"]]
assert files and all(p.is_file() or p.is_symlink() for p in files)
print(json.dumps({"packages":len(src),"files":len(files)}))
PY
wayland-scanner --version
hb-host capabilities
hb-host thermal
hb-host battery
hb-host graphics
