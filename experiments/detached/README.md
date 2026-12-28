# Submit once and check later

[Physical Xiaomi and Pixel results](../../results/detached-20261228/README.md)

A single Workbench job now owns the full sequence. Android starts the next stage on success. ADB carries the initial request, observations and any cancellation. No host process schedules subsequent stages. Install the [updated developer APK](../README.md) before using this protocol. Do not update it during an active job.

## Test a disconnect

Use one selected device. The [soak plan](soak.json) checks Node, waits 25 seconds, runs an encrypted HTTP server for over ten minutes, then compiles and executes a small C program. The server and its client both run on the phone. The TCP port only binds to loopback.

```sh
workbench() { ./hb work --serial "$DEVICE" "$@"; }
workbench start
workbench import disconnected experiments/pong
workbench --id soak1 --timeout 1200 plan disconnected experiments/detached/soak.json
workbench status soak1
```

Once the submission succeeds you can quit the client, unplug USB or disconnect a specific wireless transport. On return, use the same device and job ID. Another checkout with the CLI can read the active image directly from the phone.

```sh
workbench list
workbench status soak1
workbench events soak1
workbench follow soak1
workbench wait soak1
workbench export disconnected offline ./offline
```

* `status` reports the owner, image, deadline, project revision, stage, completed count, PID, elapsed milliseconds, heartbeat and retained byte range. The controller refreshes progress about every five seconds even during a silent command. A heartbeat proves the supervisor is responsive. Check the stage, log and output to determine whether the compiler is advancing.
* `events JOB [START]` reads [intents and results](../workbench/ACTIONS.md) from an optional zero-based position. Filter for records with an `exit` field to read completed stages across both formats. A committed nonzero exit stops the sequence. A cancellation or deadline can leave an unresolved intent. Consult the terminal job record for the outcome.
* `follow` writes command output to stdout and progress and terminal JSON to stderr. It reports the next byte offset at stage changes and about every 30 seconds. To resume an existing capture, use `workbench --offset "$(wc -c < capture.log | tr -d ' ')" follow soak1 >> capture.log` if no bytes were dropped. Otherwise use the reported absolute offset. Four 256 KiB segments retain recent output. If rotation overtakes the client, it reports the gap explicitly.
* `wait` and `follow` retry observation indefinitely by default. Bound each outage with `--reconnect SECONDS`. Wireless IPv4 serials retry the same endpoint. USB resumes on the same serial when plugged back in. An expired observation window does not cancel the job. Reattach once connectivity returns. A changed wireless debugging port requires the new serial.
* `workbench cancel soak1` targets the process group. Pending cancellations skip execution. A user cancellation or exhausted execution budget ends the job. A temporary Android scheduling stop leaves it eligible for another attempt.
* If the link drops during submission, use the ID printed before transfer. Check status and retry the identical request with the same ID if needed. The archive, timeout and ready marker publish together in one directory rename. Reusing the ID with different bytes or timeout fails. An incomplete transfer cannot start a job. Do not depend on the ordering of independent submissions. Put dependencies in one plan.
* A job using a host-side model, forwarded socket or mounted external resource still depends on that resource. Use on-device inputs for disconnected runs.

## Automatic recovery

Every new Workbench job uses the same service. No recovery flag, SDK or application changes are required. The regular lab APK retains its existing quarantine policy. [Pixel worker-death observations](../../results/recovery-20261228/README.md) cover a separate test installation.

* Workbench registers a persisted Android JobScheduler check before accepting work. A one-shot check requests an earlier opportunity after a job starts. A periodic check remains armed until `workbench stop` drains the queue. Android controls when these run. A force-stop, disabled package, locked credential storage, exhausted quota or vendor restrictions can defer or prevent execution. Reopen Workbench with `start` if needed. No host is required for scheduled recovery.
* The worker holds an exclusive workspace lease. The durable owner names the job and request digest in the selected image. Recovery resolves that job first, checks the request and revision, then reads the ordered stage results. Damaged journals, conflicting claims, prior unrecognized interruptions and uncertain process cleanup can require inspection.
* The controller syncs an intent before launch and appends the matching result after the command returns. A heartbeat never commits a stage. The first unfinished command runs again with its working directory, home, caches and build outputs still present. A single `run` is one stage. Incremental build tools decide which files they can reuse. This does not save process memory, sockets or a consistent filesystem snapshot. A power loss can damage partial build files.
* A direct command or controller killed by SIGKILL can retry. A build tool that reports an ordinary nonzero exit after losing a descendant still fails the stage. A committed failure stops the sequence. The execution budget excludes time waiting for Android between attempts. For abrupt process death, the previous attempt is charged through its last readable heartbeat with a one-second minimum. This is approximate.
* Delivery is **at least once** for interrupted commands. For instance, an accepted POST can be repeated after a crash before the local completion record. A replacement intent carries `mayRepeatEffects` and references the unresolved intent. The command receives the same `HB_ACTION_ID` on retry. Use a service with deduplication for effects that must happen once. A changed project or invalid checkpoint stops recovery.
* `status` distinguishes a pending or active recovery from a disconnected host. Offline it exits 2 and includes a timestamped `lastKnown` snapshot if available. The host cache excludes command arguments and stdout and stderr. It is keyed by device serial and session. A new named session such as `./hb work --serial "$DEVICE" --session retry start` has independent storage, jobs and extraction costs. Use the same session for subsequent commands.
* [The recovery plan](recovery.json) uses the imported pong project. It compiles a C executable, runs the encrypted Node HTTP workload, then executes the artifact and checks its hash in the log. Follow the same import and plan procedure above with a fresh job ID. Use a disposable installation for deliberate process-death tests.

## Node source and Webpack

For the pinned Pixel experiment, the lab APK must contain both the Node and Monaco archives. The workbench checks the lab signature and image digest and extracts a separate copy. It cannot inherit partial objects from the lab UID. The original host-driven lab run and its app data remain separate. Allow space for the second build. The standard projects image lacks the source archives.

```sh
./hb work --lab-apk "$SOURCE_LAB_APK" build
workbench install
workbench start
stage=$(mktemp -d)
cp experiments/detached/node/{prepare.sh,drive.py} results/node-pixel-20261227/{build.sh,monaco.sh} "$stage/"
workbench import source "$stage"
workbench --id node1 --timeout 86400 plan source experiments/detached/node.json
workbench follow node1
```

The preparation stage fixes the pinned GCC 14.2 build of Ada by compiling just that object at `-O2`. Other objects retain the original flags. The on-device driver uses the archived bounded Ninja recipe, emits the latest compiler output as it runs, and stops on a failed or zero-progress slice. The Webpack stage checks the linked Node hash and module count. The 24-hour limit applies to the whole plan. Thermal status is sampled at job start and end. The previous host's between-slice cooling check is not implemented inside the guest.
