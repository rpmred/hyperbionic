#!/usr/bin/env bash
# Keep the signed baseline build and source tree unchanged.
set -euo pipefail
cd "$(dirname "$0")/../.."
d=$PWD/.work/diagnostic
mkdir -p "$d/.work"
cp -R pilot "$d/"
if [[ ! -e "$d/references" ]]; then ln -s "$PWD/references" "$d/references"; fi
cp .work/{pilot.jks,*.deb,shroot-*.tar.gz} "$d/.work/"
cd "$d"
mv pilot/fixture/probe.c pilot/fixture/original.c
cp pilot/diagnostics/profile.c pilot/fixture/probe.c
python3 - <<'PY'
from pathlib import Path
src = Path("pilot/src/Pilot.java")
s = src.read_text()
a = s.index('        for (String name : new String[]{"walk"')
b = s.index('    @Override public void onStart', a)
src.write_text(s[:a] + """        if (pairs == 0) {
            run("buildtest",false,-2,"");
        } else {
            run("reopen",false,-3,"");
            for (int i = -1; i < pairs; i++) {
                run("phases",(i & 1) == 0,i,null);
                run("phases",(i & 1) != 0,i,null);
            }
        }
    }

""" + s[b:])
PY
bash pilot/build.sh
