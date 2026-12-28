"""Run one trusted developer request under the installed Linux toolchain."""

import fcntl
import hashlib
import json
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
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


CHUNK = LIMIT // 4
HEARTBEAT = 5


def stages(request):
    if request["action"] == "run":
        steps = [{"name": "run", "argv": request["argv"]}]
    else:
        steps = request["stages"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 256:
        raise ValueError("expected 1 to 256 stages")
    seen = set()
    for step in steps:
        key = name(step["name"])
        args = step["argv"]
        if key in seen or not isinstance(args, list) or not args or not args[0]:
            raise ValueError("invalid or duplicate stage")
        if not all(isinstance(arg, str) and "\0" not in arg for arg in args):
            raise ValueError("invalid argument")
        seen.add(key)
    return steps


def commit(job, filename, content):
    tmp = job / ("." + filename)
    with tmp.open("w") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(job / filename)
    directory = os.open(job, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def publish(job, progress):
    commit(job, "progress", json.dumps(progress))


class Output:
    """Fixed-size segments, named by absolute byte offset. Keep the newest four."""

    def __init__(self, job):
        self.job = job
        self.end = 0
        self.first = 0
        segments = sorted(int(p.suffix[1:]) for p in job.glob("log.[0-9]*"))
        if segments:
            self.first = segments[0]
            last = segments[-1]
            self.end = last + (job / f"log.{last}").stat().st_size

    def write(self, data):
        while data:
            pos = self.end % CHUNK
            start = self.end - pos
            if start - self.first >= 4 * CHUNK:
                (self.job / f"log.{self.first}").unlink()
                self.first += CHUNK
            with (self.job / f"log.{start}").open("ab") as stream:
                n = stream.write(data[: CHUNK - pos])
            self.end += n
            data = data[n:]


def supervise(job, request, src, env, attempt, guard):
    plan = stages(request)
    output = Output(job)
    begin = time.monotonic()
    info = {
        "attempt": attempt,
        "request": (job / "sha").read_text().strip(),
        "project": request["project"],
        "stages": len(plan),
        "completed": 0,
        "revision": (job / "revision").read_text(),
    }

    # Commit the whole (bounded stage count) log atomically. The heartbeat is
    # diagnostic only. It can lag a commit or be torn without changing replay.
    events = job / "events"
    history = events.read_text() if events.exists() else ""
    elapsed = 0
    for line in history.splitlines():
        event = json.loads(line)
        if any(
            event[k] != info[k] for k in ("request", "revision", "project", "stages")
        ):
            raise ValueError("checkpoint identity changed")
        elapsed = event["elapsedMs"]
        if event.get("event") == "retry":
            continue
        index = info["completed"] + 1
        if event["index"] != index or event["stage"] != plan[index - 1]["name"]:
            raise ValueError("invalid checkpoint order")
        if event["exit"]:
            return event["exit"] if event["exit"] > 0 else 128 - event["exit"]
        info.update(completed=index, stage=event["stage"], index=index, pid=None)

    def record(**fields):
        nonlocal history
        history += json.dumps({**info, **fields}) + "\n"
        commit(job, "events", history)

    def update():
        active = int((time.monotonic() - begin) * 1000)
        info.update(
            attemptElapsedMs=active,
            elapsedMs=elapsed + active,
            heartbeatMs=time.time_ns() // 1000000,
            logStart=output.first,
            logEnd=output.end,
        )
        publish(job, info)

    for index, step in enumerate(plan, 1):
        if index <= info["completed"]:
            continue
        info.update(stage=step["name"], index=index, pid=None)
        update()
        if (job / "cancel").exists():
            return 130
        if attempt > 1:
            record(event="retry", mayRepeatEffects=True)
            attempt = 1
        with subprocess.Popen(
            step["argv"],
            cwd=src,
            pass_fds=(guard,),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as child:
            info["pid"] = child.pid
            update()
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(child.stdout, selectors.EVENT_READ)
                    due = time.monotonic() + HEARTBEAT
                    while True:
                        if selector.get_map():
                            if selector.select(max(0, due - time.monotonic())):
                                data = os.read(child.stdout.fileno(), 65536)
                                if data:
                                    output.write(data)
                                else:
                                    selector.unregister(child.stdout)
                        else:
                            try:
                                child.wait(timeout=max(0, due - time.monotonic()))
                                break
                            except subprocess.TimeoutExpired:
                                pass
                        if time.monotonic() >= due:
                            update()
                            due = time.monotonic() + HEARTBEAT
            except BaseException:
                child.kill()
                raise
        rc = child.returncode
        if not rc:
            info["completed"] = index
        info["pid"] = None
        if rc == -signal.SIGKILL:
            # Distinguish a killed process from an ordinary exit code 137.
            print("stage-killed", flush=True)
            return 137
        record(exit=rc)
        update()
        if rc:
            return rc if rc > 0 else 128 - rc
    update()
    print(json.dumps({"bytes": output.end, "truncated": bool(output.first)}))
    return 0


def execute(job, attempt=1):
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
    source = (current / "revision").read_text()
    if (
        attempt > 1
        and (job / "revision").exists()
        and (job / "revision").read_text() != source
    ):
        raise ValueError("source revision changed")
    commit(job, "revision", source)
    if request["action"] == "export":
        path = (build / request["file"]).resolve(strict=True)
        if not path.is_relative_to(build.resolve()) or not path.is_file():
            raise ValueError("invalid artifact")
        shutil.copyfile(path, job / "artifact")
        with (job / "artifact").open("rb") as f:
            print(hashlib.file_digest(f, "sha256").hexdigest())
        return 0
    if request["action"] not in ("run", "plan"):
        raise ValueError("invalid request")
    env = dict(
        os.environ, HOME=str(home), HB_BUILD=str(build), GOCACHE=str(home / "go-cache")
    )
    # An orphaned direct child can outlive its controller. Keep its file
    # description locked across exec so a replacement waits for it to leave.
    with (job / "lease").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        return supervise(job, request, current / "src", env, attempt, guard.fileno())


if __name__ == "__main__":
    sys.exit(execute(ROOT / ".jobs" / name(sys.argv[1]), int(sys.argv[2])))
