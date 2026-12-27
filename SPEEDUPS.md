# Speedups for the Linux route, from the ndk-perf-base work · 26 December 2026

The engine, path cache and job-record changes described here have been merged into Hyperbionic. The initial patch is retained for comparison only. See the [engine documentation](docs/engine.md) for the current implementation and the [research archive](research/ndk-perf/) for the original benchmarks.

The phone results below refer to the path-cache revision before the job-record change. The local revision `41051ce` corresponds to [`1165319`](https://github.com/rpmred/hyperbionic/commit/1165319). The published history omits a device identifier from this note. The tested source code is unchanged.

## Where the target stands on the phone

**Not met for the scored short jobs, but much closer.** Pixel 11 Pro XL, Android 17, from the adb shell and not in the app. Medians in ms of 300 runs taking turns, on any core, with your control's way of starting:

| Job | Native | `ccaa425` | This branch |
| --- | ---: | ---: | ---: |
| A program that does nothing | 0.72 | 3.90 (+3.17) | 1.30 (+0.58) |
| Walk 256 files | 4.00 | 11.83 (+7.83) | 5.45 (+1.45) |
| Eight children | 10.15 | 24.44 (+14.29) | 19.50 (+9.36) |

At p95 the walk went from +10.58 to +1.81 and the children from +21.16 to +14.76. On the biggest core alone the walk went from +3.97 to +0.76. The phone was asleep, and another session's app tests may have been running, so read the differences, not the absolute times.

Your app allows about 1.1 ms for the walk and 1.6 ms for the children (10% of the controls in [performance](docs/performance.md)). The walk is near that. The children are not: each program a guest starts loads the engine again and has its own image mapped by hand, and I found nothing large left to remove there. The VM hid all this, because its page faults and its calls to other cores cost far less than the phone's.

**In the app** the branch passed 45 of 45 jobs on 27 December and still missed the target: the Linux walk was 3.7 ms over (+40%) and the children 10.7 ms (+89%). But the direct walk, which has no engine, was already 2.3 ms over (+27%). That is the sync of the job record, which every job waited for.

## Branch `review/job-record`: jobs in quick succession don't wait for storage

It adds one change to this branch. Only the first of several jobs waits for the sync. Between jobs the record names the current boot of the phone, so it survives the death of the app and still counts as cut short after a power loss. After 250 ms without a job it goes back to idle.

- **What it doesn't help:** the first job after a pause still pays about 2.5 ms.
- **What it costs:** if the app is killed within those 250 ms and the phone restarts before the app is used again, the workspace is quarantined although its files are fine.
- **Checked:** `JournalTest` tries every mix of pages that a power loss can leave during 200 jobs, and three deliberate mistakes make it fail. In the app on the phone the `smoke`, `host`, `reopen`, `guest`, `faults`, `crash` and `recovery` suites pass. **No real power loss or restart was tried.**
- **Times:** not measured properly yet, because the phone was building Node.js.
- **An older gap, unchanged:** an idle record can reach storage before the files of the last job do. Only a `syncfs` before it would rule that out.

## What changed

- **An engine that stays** (`tawcroot -k`, `vendor/tawcroot/include/keep.h`, used by `host/job.c`). Installing the seccomp filter interrupts every core and waits for those that sleep: 0.2 ms after a short program, up to 1 ms after the walk. Now that and the rest of the set-up happen once per app process and image, and each job is a message. Jobs are still the app's own children with their own process groups, each sees what the app changed in the image since the last one, and they die with the app. A job for a second image while one runs, or any trouble with the engine that stays, means a start the usual way. **It costs one more process** towards Android's limit of 32.
- **Opens off a directory's fd** no longer add an entry per file to the shared table. The table is a file on `/data`, so each new page of it costs a slow page fault. The walk's went from 193 to 105.
- **An open of a file just looked at** needs no second look (`stat`, then `open`, as `find`, `git` and the walk do).
- **The filter** has 174 instructions, not 434. The kernel runs a new one once for each call number.

## Faults fixed

- **Programs with detached threads crash from their second start on.** Seen on the phone too. A musl thread that nobody joins ends by unmapping its own stack and calling `exit`. That call still stops in the engine, on a spare signal stack that a thread only gets at its first stop.
- **A link that ends in `/`** (`l -> f/`, with `f` a file): one `lstat` of `l/x` makes the cache hold `l` as plain `f`. From then on `stat` and `open` of `l` succeed where Linux says `ENOTDIR`, and an open with `O_CREAT` gets the file itself instead of `EISDIR`.
- **A `chroot` in another thread during a path walk:** the old root's answer is cached under the new root's name, so later calls can reach the wrong file. Only the in-process test shows this one.

## Checks

- **VM:** all 1,104 tests pass. Each fault, and each deliberate mistake I put into the new code, makes a test fail.
- **Phone:** 1,093 of 1,102 pass. The other nine are the shared-memory checks (`shm: …`) that fail there with TAWC's untouched engine too.
- **Both:** 810,927 random calls agree with the kernel, 98% of them made without a stop.
- **`tests/native/jobs.c`** runs your real `host/job.c` from a shell on the phone: cancel, timeout, a missing program, the staying engine killed, the image replaced, two images at once, the app killed. **It has not run inside the app**, but `./hb build --offline` and `./hb verify` pass with this branch.

`inputs.lock` is refreshed for NDK 28.2. The line in `docs/engine.md` that no check has run on a phone is out of date with this branch.

## The first patch (superseded)

A patch for `vendor/tawcroot` cuts `git status` time by about 45% on the Pixel. It targets one of the two failures in [qualification](docs/qualification.md), file traversal. **It isn't ready to ship:** TAWC's own tests haven't been run on it yet, and it hasn't been measured with your probe or inside your app.

## Shared phone: check your last two captures

My benchmarks used the same Pixel from 13:55 to about 14:16 local time. That overlaps with `phone-20261226-185542Z`, `-185856Z`, `-190004Z` and `-191323Z`. Each may have slowed the other, so repeat those captures before relying on them, the failed file p95 (1.26 ms over) in particular. The phone then dropped off USB at about 14:16. It did the same this morning, and that time it hadn't restarted.

## Patch 1: check each folder once, not on every call

`path_walk.c` makes one `readlinkat` call for every folder in a path, on every file call. An `lstat` of `src/m1/deep/er/f1.txt` from `/root/repo` needs 8 kernel calls to find and read the file, and 3 with the patch (counted from the code, once the folder is remembered):

- The kernel has just resolved the working folder and any open folder, so they can't contain links. The walk starts after them.
- Folders that were already walked are remembered with device, inode and creation time. One `statx` confirms them, so a replaced folder is noticed. The memory is dropped on `chroot`.

Medians in ms of 21 alternating runs, pinned to CPU 5, in the adb shell and not in an app, with both `/dev` and `/proc` bound as you do:

| Command | No engine | Now | Patched |
| --- | ---: | ---: | ---: |
| `git status`, 2,000 files, one thread | 32.86 | 131.60 | 75.39 |
| `git status`, 2,000 files, default threads | 37.13 | 183.98 | 96.78 |
| `ls -lR` of the Python library | 10.89 | 32.32 | 26.94 (ranges overlap) |
| `tar` of the Python library to `/dev/null` | 11.77 | 86.50 | 80.28 (ranges overlap) |
| 50 program starts in `bash` | 113.01 | 227.47 | 227.89 (no change) |

Expect less for your 256-file test than for `git status`. Its folder (`/tmp/tree`) is only two levels deep, and most of each call's cost there is elsewhere.

Your vendored source is identical to the version I patched, and the patch applies cleanly:

```sh
git apply --directory=vendor patches/tawcroot-path-walk.patch
```

It changes `path.c`, `path_walk.c`, `syscalls_fs.c`, `path.h` and `path_walk.h`, so `inputs.lock` needs new hashes for those and for the ARM64 binary. Run your link, rename, descriptor and unlink tests before keeping it.

## Still open: program starts

This is your larger failure (+32% for eight children, and 1.17 against 9.32 ms for one fork and exec). The patch doesn't help it. Each `execve` starts the engine again and rebuilds its state. I'm looking at that next and will update this note with what I find.

## Other parts, in `~/ndk-perf-base/guest-runtime`

| Part | Use for Hyperbionic | State |
| --- | --- | --- |
| `warm_start` | Direct route, when the same packaged tool starts many times. Copies an already loaded program | In the adb shell, 2.25 against 10.24 ms for a small Android program and 39.89 against 155.49 ms for one with many libraries. Only about 1.2x for small glibc programs. Not tried in an app |
| `GuestProcess` | Runs a program inside a declared service process, which Android's limit of 32 child processes shouldn't count | Never run on a phone |
| `core_share` | None. It helps engines that have a separate supervisor process, and tawcroot has none | |
| Hints and copy-free frames | None while Hyperbionic is headless | Never run on a phone |

Copies made by `warm_start` share one memory layout and are children of the stopped process, so your job supervision would have to follow them.
