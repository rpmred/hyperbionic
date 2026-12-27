"""Record the vendored engine's sources, and the binary they were found to make."""

import json
from pathlib import Path
import sys

from inputs import LOCK, ROOT, digest

if __name__ == "__main__":
    LOCK["tawcroot"]["files"] = {
        str(f.relative_to(ROOT)): digest(f)
        for f in sorted((ROOT / "vendor/tawcroot").rglob("*"))
        if f.is_file()
    }
    if len(sys.argv) > 1:
        LOCK["tawcroot"]["arm64"] = digest(Path(sys.argv[1]))
    (ROOT / "inputs.lock").write_text(json.dumps(LOCK, indent=2) + "\n")
