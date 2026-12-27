# The Linux engine and what was changed in it

[Costs](performance.md) · [Running jobs](implementation.md) · [Source](../vendor/tawcroot)

`vendor/tawcroot` began as TAWC's tawcroot (revision `dbbb002`, in [inputs.lock](../inputs.lock)). It runs a Linux program as an ordinary Android process and corrects the system calls that would otherwise see the wrong files, users or links. Upstream has the kernel stop the program at each such call. The changes here avoid most of those stops and shorten the rest.

## How a call is answered now

1. **Without a stop.** The engine keeps a patched copy of the dynamic loader, libc and each static program next to the image, in `<store>.shim/`. In the copy, the instructions that enter the kernel for the calls the engine answers jump to the engine instead. The originals are never written to.
2. **From memory.** A table shared by all processes of a session maps a guest directory to the real one, so a path is walked once. Renaming, linking or removing a name drops the entries that contain that name.
3. **In fewer steps.** Paths go to the kernel relative to the working directory or the open directory where that is shorter. A new program starts by handing the engine's state on through inherited files and memory in place of building it again.
4. **Emulated hard links only where there are any.** Android refuses hard links to apps, so the engine keeps linked files in a store and puts special symlinks in their place. A bitmap of the store's files tells it which open files need their link count corrected. Before, it asked the kernel about every ordinary file.
5. **With a stop.** Anything unusual still takes upstream's route, and every shortcut falls back to it when it is unsure.

## Checks

`tests/engine/run.sh` runs upstream's 1,090 tests against either engine. It needs upstream's checkout at `references/tawc`, which is not part of this repository. With this one, 1,089 pass. The other counts kernel calls for a path the table has not met, and expects 3 where this engine makes a few more to fill the table. [harness.patch](../tests/engine/harness.patch) holds the changes the test harness needed. The same script compares the engine's string routines with libc's.

Further checks compared the engine with a plain `chroot` in a Linux VM: file operations and their errors, signal masks, threads, and 40 runs of processes renaming, linking and removing directories under each other. The results were the same except for `/proc/version`, which the engine changes on purpose.

These checks ran on Linux 6.x in a VM with 4 KiB pages. On the Pixel, 1,093 of 1,102 of upstream's tests passed. The other nine check shared memory and fail there with the unchanged engine too. [Details](../SPEEDUPS.md#checks)

## Where it is not exact

- **Files changed from outside.** A session does not see that something other than its own processes replaced a directory with a link. Start a new session after editing the image from outside.
- **Permissions of a crossed directory.** `a/../b` works even if `a` was made unreadable after it was first used.
- **Names in `/proc`.** `/proc/self/maps` names the patched copy of libc and the loader.
- **Backtraces** through the engine's entry code stop there, as it has no unwind records.
- **Static programs** are patched from their second start on. Go programs are left alone, so their calls still stop.
- **Bad pointers.** A program that unmaps memory without libc and then passes that address as a path gets SIGSEGV where Linux reports EFAULT.
- **Working directory.** If one thread changes it at the very moment another starts a program with `vfork`, the child may resolve a relative path against the old one.
- **Do not delete** `<store>.cache` or `<store>.shim` while a session runs.
