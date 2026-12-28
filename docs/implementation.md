# Running Hyperbionic

[Phone results](qualification.md) · [Engineering plan](../SOLUTION.md) · [Issue inventory](../COVERAGE.md)

Hyperbionic is a headless ARM64 research APK. A private Android worker runs a named job from the signed package. It launches packaged Android or static executables directly. A job that declares the Linux ABI uses one packaged TAWC component for its process tree. Both routes execute ARM64 instructions on the phone CPU. Neither uses a VM or CPU emulator.

**Use only trusted projects.** Workloads share the app UID and can modify its private data. The Linux environment provides compatibility, with no security boundary between projects. The single non-debuggable (`android:debuggable="false"`) APK runs an Android Foreground Service (`WorkService`, type `specialUse`) with `INTERNET`, `ACCESS_NETWORK_STATE`, and `RECEIVE_BOOT_COMPLETED`, exposing a shell-only (`Binder.getCallingUid() == SHELL_UID`) discovery provider (`WorkProvider`) over authenticated loopback HTTP (`adb forward`) and a local `DnsProxy` backed by Android's `DnsResolver`. The instrumentation entry point (`Runner`) remains for local benchmark suites.

## Build and run

The tested build host uses macOS, JDK 21, Python 3.15, CMake 4.4.4, Ninja, Make, Zig 0.16.0, bsdtar and curl. Install the Android SDK platform 37, build-tools 36.0.0, NDK 28.2.13676358 and platform-tools. Put adb and the build tools on PATH. The scripts use the NDK's Darwin host tools. Set ANDROID_HOME if the SDK lives outside ~/Library/Android/sdk. The wrapper selects Gradle 9.9.4.

```sh
./hb fetch
./hb build --offline
./hb verify
adb devices -l
export ANDROID_SERIAL='your-attached-phone-serial'
./hb run smoke --serial "$ANDROID_SERIAL"
./hb run reopen --serial "$ANDROID_SERIAL" --no-install
./hb run project.example --serial "$ANDROID_SERIAL" --no-install
```

Fetch populates the Gradle cache and verifies the 178 inputs and vendored source against [inputs.lock](../inputs.lock). Offline builds use those caches. The signed APK is at `.build/hyperbionic.apk`, with the generated catalog at `.build/assets/manifest.json` and native symbols in `.build/symbols/`. Keep the generated research key in `.cache/research.jks` local and preserve it for upgrades. Its development password is in the build script. Do not use it for distribution.

Use a stock ARM64 phone with API 34 or later. See the [qualification scope](qualification.md) and [preview measurements](../results/preview-20261228/README.md). The APK is about 558 MB. Allow space for the extracted Linux image (around 1.56 GB of file data), compiler caches, build outputs and previous image generations. The first Linux job expands the image. Direct jobs can run without extracting it. By default run and qualify update the app in place. Both check the installed APK hash. Use `--no-install` to require an exact existing install. `./hb beside` packages the last build again under the name `dev.hyperbionic.beside`. Adding `--beside` to run or qualify uses that copy and leaves an installed app and its data alone. The copy has its own image, so it needs the same space again.

## Add a project

Copy [projects/example](../projects/example) to a new folder under `projects/`. Name it with a lowercase letter or digit followed by up to 47 lowercase letters, digits, underscores or hyphens. Put regular source files under `src/`. The builder copies their contents into `/work/projects/<name>/`. Source symlinks are rejected. Edit [project.json](../projects/example/project.json) and update paths to the new name.

- The project importer currently accepts `abi: linux`. Use absolute guest paths for the executable and all declared ELF dependencies in `requires`. Include the entry executable. The packager checks those roots and their linked providers. Scripts and dynamic discovery still need test coverage.
- Supply `argv` as separate strings. For a shell script, explicitly invoke `/bin/sh` with its path. PATH is `/opt/node/bin:/opt/go/bin:/opt/python/bin:/usr/bin:/bin`. [What the image can build](#what-the-image-can-build) lists the tools. Include all offline inputs. The example uses GCC and returns `result=42`.
- Set `expect` to the exact trimmed UTF-8 stdout. Success requires exit zero, no signal, no truncation and clean completion. The default timeout is 30,000 ms and the maximum is 600,000 ms.
- Rebuild, verify and run `./hb run project.NAME --serial "$ANDROID_SERIAL"`. The packaged job ID selects its prevalidated route. A new image digest creates a separate generation and [inherits idle workspace data](preview.md#upgrade-contract).

Direct Android jobs require a packaged binary. Add the target in [CMake](../CMakeLists.txt), package it in [native.sh](../tools/native.sh), register its ABI, entry and plugins in the catalog and update the explicit artifact checks in build, elf and verify. The [SDK](../sdk) supplies cross-compilation settings, capability probes and target-only pkg-config lookup. There is no generic importer for Android packages yet.

## What the image can build

The base image includes 451 offline programs, and active `WorkService` / `RecoveryService` sessions automatically configure host-assisted guest DNS (`DnsProxy` via `127.0.0.53:53` -> Android `DnsResolver`) so tools like `npm`, `node`, `python3`, and `go` resolve external hosts without manual `/etc/hosts` edits.

| Kind | Included |
| --- | --- |
| Compilers | GCC 14 for C and C++, binutils, TinyCC, CPython 3.15.3, Node.js 26.15.1 with npm, Go 1.27.5 with cgo, Rust, Cargo, TypeScript |
| Build systems | Make, CMake with CTest, Ninja, Meson, Autoconf, Automake, Libtool, pkg-config |
| Generators | Bison, Flex, M4, Perl, gettext |
| Sources and archives | Git, ripgrep, curl, patch, diff, tar, gzip, bzip2, xz, zstd, file |

The image omits Clang, Java, Ruby, gdb, strace, zip and unzip, rsync, bc, makeinfo and wget. There is no dpkg or apt, so a missing Debian package has to be added to [inputs.lock](../inputs.lock) and the image rebuilt. GCC's sanitizer libraries are absent, so `-fsanitize` does not link.

The `tools` suite creates an Autotools, a CMake and a Meson project, each with a shared library, a threaded C++ program and tests, builds and installs them, and takes a Git repository through commit, merge, clone and fsck. Run it with `./hb run tools --serial "$ANDROID_SERIAL"`. These four jobs passed in the app on the Pixel on [27 December](../results/pixel-20261227.md#project-runs).

Git writes objects by renaming them into place (`core.createObject = rename` in the image). Android refuses hard links to apps, and with those refused in the VM, emulating one per object made a commit of 2,404 files take 41% longer than native. Renaming took 5% longer.

## Qualification

```sh
./hb qualify --serial "$ANDROID_SERIAL" --pairs 60
./hb report results/phone-20261226-185542Z
```

Qualification runs smoke, reopen, storage faults, a deliberate worker crash, recovery, project builds, builds with common tools, saved outputs, phase diagnostics, declared user projects and paired timings. Fault injection uses disposable test data. The crash test terminates only the app's private worker. Individual functional suites also run through `./hb run SUITE`. Run `projects` before `saved` and `crash` before `recovery`. Select `direct` or `linux` with `--pairs 30` through `--pairs 100` for one timing series. Store the complete UTC results directory with its device.json. Review project output before sharing logs.

Exit 0 means the requested checks passed, 1 means valid measurements exceeded the cap, and 2 means invalid evidence or execution failure. A successful functional suite alone gives no speed rating. The captured qualification above returns 1 because three of the six measured cases exceeded the ceiling.

## Ownership and failure handling

| Location | Responsibility |
| --- | --- |
| [app](../app/src/dev/hyperbionic/lab) | Instrumentation, bounded queue, private worker, job tokens, exclusive workspace lock and publication |
| [host](../host/include/hyperbionic.h) | JNI and C job lifecycle, process groups, cancellation, timeouts, 16 KiB per output stream and cleanup status |
| [linux](../linux) and [vendor/tawcroot](../vendor/tawcroot) | Translation of a Linux launch request and the pinned compatibility component |
| [tools](../tools) | Supply verification, image creation, job routing, APK assembly, phone execution and scoring |
| [tests](../tests) | Independent launch control, workload recipes, negative checks and fault injection |

The worker stages the image in app-private storage, checks its digest, publishes by rename and keeps the root and link metadata together. Before a job starts, the worker records it in the workspace file `jobs`. Only the first of several jobs waits for a sync: until 250 ms pass without a job, storage keeps a record that counts as an interruption after a restart. The [record](../app/src/dev/hyperbionic/lab/Journal.java) has two checksummed 4 KiB pages that take turns, so a torn write leaves the other page readable. A job that never reached its end, an unreadable record or uncertain cleanup quarantines that workspace. The worker refuses to reuse it. The end of a job is not synced, so a power loss shortly after a job finished can quarantine a workspace whose files are fine. So can a restart of the phone if the app was killed in those 250 ms and not used again before. There is no automatic repair, migration, export or garbage collection yet. Keep original sources outside the app. Clearing app storage or uninstalling destroys private results. App restart and worker loss have been tested. Power-loss durability is open.
