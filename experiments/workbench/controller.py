"""Run one trusted developer request under the installed Linux toolchain."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path("/work")
LIMIT = 1024 * 1024


def name(value):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", value):
        raise ValueError("invalid name")
    return value


def install(archive, project, revision):
    versions = project / "versions"
    versions.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=versions))
    try:
        if sum(item.file_size for item in archive.infolist()) > min(
            512 << 20, shutil.disk_usage(project).free - (64 << 20)
        ):
            raise ValueError("insufficient space or oversized archive")
        for item in archive.infolist():
            if item.filename == "request.json":
                continue
            path = Path(item.filename)
            if path.is_absolute() or ".." in path.parts or path.parts[:1] != ("src",):
                raise ValueError("unsafe path")
            target = stage / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open("xb") as dest:
                shutil.copyfileobj(source, dest)
            target.chmod(0o755 if item.external_attr >> 16 & 0o111 else 0o644)
        if not (stage / "src").is_dir():
            raise ValueError("empty project")
        (stage / "revision").write_text(revision)
        link = project / ".new"
        link.unlink(missing_ok=True)
        link.symlink_to(stage.relative_to(project))
        link.replace(project / "current")
    except BaseException:
        shutil.rmtree(stage)
        raise


def execute(job):
    payload = job / "request.zip"
    with payload.open("rb") as f:
        revision = hashlib.file_digest(f, "sha256").hexdigest()
    if revision != (job / "sha").read_text().strip():
        raise ValueError("transfer hash mismatch")
    with zipfile.ZipFile(payload) as archive:
        request = json.loads(archive.read("request.json"))
        project = ROOT / "spaces" / name(request["project"])
        project.mkdir(parents=True, exist_ok=True)
        if request["action"] == "import":
            install(archive, project, revision)
            print(revision)
            return 0
    current = (project / "current").resolve(strict=True)
    build = project / "build"
    home = project / "home"
    for path in (build, home):
        path.mkdir(exist_ok=True)
    (job / "revision").write_text((current / "revision").read_text())
    if request["action"] == "export":
        path = (build / request["file"]).resolve(strict=True)
        if not path.is_relative_to(build.resolve()) or not path.is_file():
            raise ValueError("invalid artifact")
        shutil.copyfile(path, job / "artifact")
        with (job / "artifact").open("rb") as f:
            print(hashlib.file_digest(f, "sha256").hexdigest())
        return 0
    if request["action"] != "run" or not isinstance(request["argv"], list):
        raise ValueError("invalid request")
    env = dict(
        os.environ, HOME=str(home), HB_BUILD=str(build), GOCACHE=str(home / "go-cache")
    )
    with subprocess.Popen(
        request["argv"],
        cwd=current / "src",
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    ) as child:
        offset = 0
        with (job / "log").open("wb", buffering=0) as log:
            while data := os.read(child.stdout.fileno(), 65536):
                if offset < LIMIT:
                    log.write(data[: LIMIT - offset])
                offset += len(data)
        print(json.dumps({"bytes": offset, "truncated": offset > LIMIT}))
        return child.wait()


if __name__ == "__main__":
    sys.exit(execute(ROOT / ".jobs" / name(sys.argv[1])))
