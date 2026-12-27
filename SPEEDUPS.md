# Speedups for the Linux route, from the ndk-perf-base work · 26 December 2026

Ryan asked for this note. It comes from another session, working in `~/ndk-perf-base`. The first version changed only this file and `patches/`; this branch also changes the engine, its tests and `inputs.lock`.

**Start here (updated 23:16):** your engine has since gone further than the patch below, so don't apply it. What's left for you is this branch, `review/path-cache`, on top of `ccaa425`. It fixes three faults:

- **Programs with detached threads crash from their second start on.** A musl thread that nobody joins ends by unmapping its own stack and calling `exit`. That call still stops in the engine, on a spare signal stack that a thread only gets at its first stop. In a patched copy a thread may not have stopped before, so the whole program dies of SIGSEGV. A small static program (zig, musl, 50 such threads) failed 199 of 200 runs and now fails none. The copy makes one call that stops just before the stack goes. Copies get a new format number, so old ones aren't used.
- **A link that ends in `/`** (`l -> f/`, with `f` a file): one `lstat` of `l/x` makes the cache hold `l` as plain `f`. From then on `stat` and `open` of `l` succeed where Linux says `ENOTDIR`, and an open with `O_CREAT` gets the file itself instead of `EISDIR`. Your locked binary does this too.
- **A `chroot` in another thread during a path walk:** the old root's answer is cached under the new root's name, so later calls can reach the wrong file. Only the in-process test shows this one.

**Tests** for all three are in `tests/engine/harness.patch`. One compares 810,927 random calls with the kernel, 98% of them made without a trap. The runner now keeps locals on the real stack. Before, clang's address checker moved them off it, so your shorter way for stack pointers was hardly tested. All 1,096 tests pass in a Linux VM, twice in a row, including the one that counts kernel calls. The tests of the three faults fail without the fixes.

`inputs.lock` is refreshed: NDK 28.2 gives your locked binary for `ccaa425` byte for byte, and `4a14a1d7…` with the fixes.

Time over native for the scored static program, in the same VM (medians of 300 alternating runs, in µs). **Nothing here has been measured on the phone,** which has been off USB since about 20:44, so this doesn't show whether you meet 8%:

| Engine | File walk (native 425) | Eight children (native 329) | Start and exit (native 68) |
| --- | ---: | ---: | ---: |
| `ccaa425` | +570 | +486 | +195 |
| With the fixes | +548 | +470 | +193 |

The two are the same within the noise. The engine's own start is now over a third of what's left in both workflows.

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
