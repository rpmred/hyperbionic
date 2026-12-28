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
import zlib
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
    sync_directory(job)


def sync_directory(job):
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


def encoded(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode()


class LocalLog:
    """One ordered stream. poll(start) reads a stable prefix and sets the append cursor.

    commit_intent and append_result return the committed zero-based position.
    A future adapter must reject stale writes and return from commit_intent
    only after approval. An ambiguous acknowledgement must stop dispatch.
    """

    def __init__(self, job, stream):
        self.path = job / "events"
        self.stream = stream
        self.position = self.offset = None

    def poll(self, start):
        if start < 0:
            raise ValueError("invalid cursor")
        rows = []
        with self.path.open("a+b") as log:
            fcntl.flock(log, fcntl.LOCK_EX)
            log.seek(0)
            position = 0
            modern = False
            while line := log.readline():
                if not line.endswith(b"\n"):
                    # No launch can follow an incomplete intent. A torn result
                    # leaves its preceding intent unresolved.
                    log.truncate(log.tell() - len(line))
                    os.fsync(log.fileno())
                    break
                row = json.loads(line)
                if "v" in row:
                    modern = True
                    checksum = row.pop("crc32")
                    if (
                        row["v"] != 1
                        or row["position"] != position
                        or row["stream"] != self.stream
                        or zlib.crc32(encoded(row)) != checksum
                    ):
                        raise ValueError("invalid action record")
                elif modern or "position" in row or "crc32" in row:
                    raise ValueError("unexpected legacy record")
                if position >= start:
                    rows.append(row)
                position += 1
            if start > position:
                raise ValueError("missing log position")
            self.offset = os.fstat(log.fileno()).st_size
            self.position = position
        return rows

    def _append(self, expected, event, fields):
        with self.path.open("ab") as log:
            fcntl.flock(log, fcntl.LOCK_EX)
            if (
                self.position is None
                or expected != self.position
                or os.fstat(log.fileno()).st_size != self.offset
            ):
                raise ValueError("stale action log cursor")
            row = dict(fields, v=1, stream=self.stream, position=expected, event=event)
            row["crc32"] = zlib.crc32(encoded(row))
            data = encoded(row) + b"\n"
            log.write(data)
            log.flush()
            os.fsync(log.fileno())
            if not self.offset:
                sync_directory(self.path.parent)
            self.offset += len(data)
            self.position += 1
        return expected

    def commit_intent(self, expected, fields):
        return self._append(expected, "intent", fields)

    def append_result(self, expected, fields):
        return self._append(expected, "result", fields)


class Actions:
    """Sequential actions, independent of how the caller selects the next one."""

    def __init__(self, log):
        self.log = log
        self.position = 0
        self.pending = None
        self.results = []
        self.elapsed = 0
        for row in log.poll(0):
            if "v" in row and (
                row["position"] != self.position or row["stream"] != log.stream
            ):
                raise ValueError("unexpected action log position")
            if self.results and self.results[-1]["exit"]:
                raise ValueError("action after failure")
            self.elapsed = row.get("elapsedMs", self.elapsed)
            if "v" not in row:
                # Earlier versions atomically replaced a history of stage exits.
                if row.get("event") != "retry":
                    self.results.append(row)
            elif row["event"] == "intent":
                self._validate(row["actionId"], row["attempt"])
                if row.get("replaces") != (self.pending and self.pending["position"]):
                    raise ValueError("invalid action predecessor")
                self.pending = row
            elif (
                row["event"] == "result"
                and self.pending
                and row["intentPosition"] == self.pending["position"]
                and row["actionId"] == self.pending["actionId"]
                and row["attempt"] == self.pending["attempt"]
            ):
                self.results.append(row)
                self.pending = None
            else:
                raise ValueError("unmatched action result")
            self.position += 1

    def _validate(self, action, attempt):
        if self.pending and (
            self.pending["actionId"] != action or self.pending["attempt"] >= attempt
        ):
            raise ValueError("conflicting action")
        if self.results and self.results[-1]["exit"]:
            raise ValueError("action after failure")
        if any(result.get("actionId") == action for result in self.results):
            raise ValueError("action already completed")

    def begin(self, action, attempt, **fields):
        self._validate(action, attempt)
        intent = dict(
            fields,
            actionId=action,
            attempt=attempt,
            mayRepeatEffects=self.pending is not None,
        )
        if self.pending:
            intent["replaces"] = self.pending["position"]
        pos = self.log.commit_intent(self.position, intent)
        if type(pos) is not int or pos != self.position:
            raise ValueError("intent not committed at expected position")
        self.pending = dict(intent, position=pos)
        self.position += 1
        return intent["mayRepeatEffects"]

    def finish(self, rc, **fields):
        if self.pending is None:
            raise ValueError("missing intent")
        row = dict(
            fields,
            actionId=self.pending["actionId"],
            attempt=self.pending["attempt"],
            intentPosition=self.pending["position"],
            exit=rc,
        )
        pos = self.log.append_result(self.position, row)
        if type(pos) is not int or pos != self.position:
            raise ValueError("result not committed at expected position")
        self.results.append(row)
        self.pending = None
        self.position += 1


def supervise(job, request, src, env, attempt, guard, log):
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

    actions = Actions(log)
    identity = {k: info[k] for k in ("request", "revision", "project", "stages")}

    def action_id(index):
        return hashlib.sha256(encoded([log.stream, identity, index])).hexdigest()

    for index, event in enumerate(actions.results, 1):
        if any(event[k] != value for k, value in identity.items()):
            raise ValueError("checkpoint identity changed")
        if (
            index > len(plan)
            or event["index"] != index
            or event["stage"] != plan[index - 1]["name"]
            or ("v" in event and event["actionId"] != action_id(index))
        ):
            raise ValueError("invalid checkpoint order")
        if event["exit"]:
            return event["exit"] if event["exit"] > 0 else 128 - event["exit"]
        info.update(completed=index, stage=event["stage"], index=index, pid=None)
    if actions.pending and actions.pending["actionId"] != action_id(
        info["completed"] + 1
    ):
        raise ValueError("pending action identity changed")

    def snapshot():
        active = int((time.monotonic() - begin) * 1000)
        info.update(
            attemptElapsedMs=active,
            elapsedMs=actions.elapsed + active,
            heartbeatMs=time.time_ns() // 1000000,
            logStart=output.first,
            logEnd=output.end,
        )

    def update():
        snapshot()
        publish(job, info)

    for index, step in enumerate(plan, 1):
        if index <= info["completed"]:
            continue
        info.update(stage=step["name"], index=index, pid=None)
        if (job / "cancel").exists():
            return 130
        snapshot()
        action = action_id(index)
        info["actionId"] = action
        info["mayRepeatEffects"] = actions.begin(
            action,
            attempt,
            index=index,
            stage=step["name"],
            elapsedMs=info["elapsedMs"],
        )
        if (job / "cancel").exists():
            return 130
        env["HB_ACTION_ID"] = action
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
        snapshot()
        actions.finish(rc, **info)
        publish(job, info)
        if rc:
            return rc if rc > 0 else 128 - rc
    if "actionId" not in info:
        # The final result was durable before the previous worker died.
        update()
    print(json.dumps({"bytes": output.end, "truncated": bool(output.first)}))
    return 0


def execute(job, attempt=1, log_factory=LocalLog):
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
        stream = job / "stream"
        if not stream.exists():
            commit(job, "stream", os.urandom(16).hex())
        key = stream.read_text()
        if not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("invalid stream identity")
        return supervise(
            job,
            request,
            current / "src",
            env,
            attempt,
            guard.fileno(),
            log_factory(job, key),
        )


if __name__ == "__main__":
    sys.exit(execute(ROOT / ".jobs" / name(sys.argv[1]), int(sys.argv[2])))
