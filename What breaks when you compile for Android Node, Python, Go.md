# What breaks when you compile for Android: Node, Python, Go

Dec 26, 2026 · @Ryan MacArthur

## Corrections to the starting list

Six claims in the starting list are outdated or wrong for Android 17.

| Claim | What is true now | Source |
| --- | --- | --- |
| App directories are mounted `noexec` | The block is SELinux, not a mount flag. Apps targeting API 29+ lose `execve` on their own data files. Mapping a library from there is still allowed. | [app\_neverallows.te](https://android.googlesource.com/platform/system/sepolicy/+/refs/heads/main/private/app_neverallows.te) |
| W^X blocks JIT compilers | Apps have `execmem`, so V8 can JIT. | [app.te](https://android.googlesource.com/platform/system/sepolicy/+/refs/heads/main/private/app.te) |
| `DT_RUNPATH` is a problem | Supported since API 24, including `${ORIGIN}`. `${LIB}` and `${PLATFORM}` are not. | [Linker changes](https://android.googlesource.com/platform/bionic/+/refs/heads/main/android-changes-for-ndk-developers.md) |
| `iconv` is missing | Present since API 28. It is missing only if your minimum API is lower. | [Bionic status](https://android.googlesource.com/platform/bionic/+/refs/heads/main/docs/status.md) |
| Blocked syscalls return an error | They raise `SIGSYS` and kill the process, so `ENOSYS` fallbacks never run. | [bun #30766](https://github.com/oven-sh/bun/issues/30766) |
| Static linking avoids loader trouble | `-static -llog` does not link: the NDK has no static `liblog`. | Built with NDK r30 |

## Platform issues that hit every runtime

Evidence: **Built** = reproduced with NDK r30. **Source** = read in current AOSP or official docs. **Reported** = from an issue tracker.

### Compile and link

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| P1 | `-lpthread`, `-lrt`, `-lutil`, `-lresolv`, `-lcrypt`, `-lgcc_s`: `unable to find library` | Drop them. The first three live in libc. | Built |
| P2 | No `pthread_cancel` or robust mutexes | Signal plus a flag; redesign the lock | Built |
| P3 | No `shm_open`; SysV and POSIX message queues are blocked | `memfd_create` (API 30+) or `ASharedMemory` | Built |
| P4 | No `aio.h`, `mqueue.h`, `wordexp.h`, `libintl.h`, `argp.h`, `obstack.h` | Bundle gettext, argp and obstack; replace the rest | Built |
| P5 | No `getcontext`, `dlmopen`, `dlinfo`, `secure_getenv`, `getaddrinfo_a`, `confstr`, `crypt` | Patch out or supply your own; assembly for coroutines | Built |
| P6 | `res_ninit` fails: `struct __res_state` is incomplete | c-ares, or `android_res_nquery` | Built |
| P7 | `PAGE_SIZE` is undeclared on 64-bit | `getpagesize()` | Built |
| P8 | At minimum API 24, these are undeclared: `getrandom`, `glob`, `iconv_open`, `posix_spawn`, `aligned_alloc`, `backtrace`, `qsort_r` | Raise the minimum: 28 covers the first five, 33 `backtrace`, 36 `qsort_r` | Built |
| P9 | libc++ lacks `std::execution::par`, `chrono::current_zone`, `move_only_function`, `<generator>`, `<stacktrace>` | Avoid them | Built |
| P10 | `std::basic_string<unsigned char>` no longer compiles | `std::vector<uint8_t>` | Built |
| P11 | Only the C/POSIX UTF-8 locale exists | ICU | Source |
| P12 | No Fortran compiler in the NDK | Third-party flang | Built |
| P13 | Building at API 37 imports symbols older devices lack, so the library will not load there | Build at your real minimum API | Source |

### Loading and executing

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| P14 | `execve` of anything in app data is denied when targeting API 29+ (SELinux) | Ship executables in the APK as `lib*.so` and run them from `nativeLibraryDir` | Source |
| P15 | `/system/bin/linker64 <file>` is still allowed, but `/proc/self/exe` then points at the linker, and scripts and static binaries fail | Use only as a workaround | Source, Reported |
| P16 | Files not named `lib*.so` are not extracted from non-debuggable apps through API 35. Debug builds hide this. | Rename them | Source |
| P17 | Targeting API 37, `System.load()` of a writable file throws `UnsatisfiedLinkError` | `setReadOnly()` first, or use `loadLibrary` | Source |
| P18 | `dlopen` defaults to `RTLD_LOCAL`, so plugins cannot see the host’s symbols | Link plugins against the host `.so` (`DT_NEEDED`) | Source |
| P19 | Private platform libraries such as `libssl` and `libcrypto` are blocked | Bundle your own | Source |
| P20 | 4 KB-aligned libraries do not load natively on 16 KB devices. Play rejects such updates from 1 February 2027. | NDK r28+, or `-Wl,-z,max-page-size=16384` | Built, [Source](https://developer.android.com/guide/practices/page-sizes) |
| P21 | Play bans downloading native code from outside Play | Ship it in the APK | [Source](https://support.google.com/googleplay/android-developer/answer/16559646) |

### Syscalls and files

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| P22 | Killed by seccomp on arm64: `io_uring_*`, `openat2`, `faccessat2`, `fchmodat2`, `rseq`, `set_robust_list`, `landlock_*`, `fanotify_*`, `keyctl`, `pkey_*`, `mbind`, SysV IPC, POSIX `mq_*`, `futex_waitv`, `cachestat` | Remove at compile time, or trap `SIGSYS` and return `ENOSYS` | Source |
| P23 | `setuid`, `setgid`, `setgroups`, `chroot`, `mount`, `sethostname` are killed too | Remove | Source |
| P24 | Older devices allow less: `close_range` kills on Android 12 | Check the OS version before calling | [Reported](https://github.com/bd-loser/bun-termux/releases/tag/v1.4.1-patched) |
| P25 | Hard links are always denied | Copy or symlink | Source |
| P26 | `/proc/stat`, `/proc/loadavg`, `/proc/uptime`, `/proc/version`, `/proc/vmstat` and cgroup files are unreadable | `sysinfo()`, `clock_gettime()`, `sysconf()` | Source |
| P27 | No `/tmp`, `/bin/sh`, `/etc/resolv.conf`, `/etc/ssl`, `/usr/share/zoneinfo` or `/dev/shm` | Pass paths in; the shell is `/system/bin/sh` | Source |

### Network

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| P28 | Targeting API 37, LAN traffic in either direction needs `ACCESS_LOCAL_NETWORK`. TCP usually times out; UDP gives `EPERM`. | Request the permission or use the system picker | [Source](https://developer.android.com/privacy-and-security/local-network-permission) |
| P29 | Loopback between user profiles is blocked for all apps | Same-profile loopback still works | [Source](https://developer.android.com/about/versions/17/behavior-changes-all) |
| P30 | Ports below 1024 fail to bind; packet sockets are denied | High ports; `VpnService` for traffic capture | Source |
| P31 | Netlink `bind`, `RTM_GETLINK` and `RTM_GETNEIGH` are denied, so there are no MAC addresses or ARP table | libc `getifaddrs`, or `ConnectivityManager` | Source |
| P32 | DNS server properties are unreadable | libc `getaddrinfo`, or pass servers from Java | Source |

### Staying alive

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| P33 | Android 17 kills apps over a RAM-based memory limit. QPR2 reports `REASON_MEMORY_LIMITER`; 17.0 and QPR1 report `REASON_OTHER` with `MemoryLimiter:AnonSwap`. | Cap the heap; test with `am memory-limiter manual <pid> <MB>` | [Source](https://developer.android.com/about/versions/17/behavior-changes-all) |
| P34 | QPR2 adds `REASON_ANOMALY` kills, for example for file descriptor leaks | Watch `ApplicationExitInfo` | [Source](https://developer.android.com/blog/posts/android-17-qpr-2-is-live-in-aosp) |
| P35 | At most 32 child processes across all apps, and CPU-heavy children can be killed | Threads; the developer option is for testing only | [Reported](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md) |
| P36 | `dataSync` and `mediaProcessing` foreground services stop after 6 hours in 24 | Pick a service type that fits, or WorkManager | [Source](https://developer.android.com/develop/background-work/services/fgs/timeout) |
| P37 | fdsan aborts on file descriptor double-close (API 30+) | Fix the ownership bug | Source |

## Node.js 26.15.1

The documented `android-configure` build fails on an x86-64 Linux host. Three upstream bugs block it, and [an open issue](https://github.com/nodejs/node/issues/65771) with three pull requests covers all of them. Node’s docs say Android is not a supported platform.

### Build

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| N1 | **Blocker.** Host tools are compiled for arm64: `Exec format error: bytecode_builtins_list_generator`. The script sets `CC` but not `CC_host`. | `export CC_host=gcc CXX_host=g++` | Built |
| N2 | **Blocker.** `undefined symbol: android_getCpuFeatures`. zlib includes the NDK header but never compiles its source. | Compile `sources/android/cpufeatures/cpu-features.c` and link it. This fixed the link here. | Built |
| N3 | **Blocker.** `mksnapshot` lacks V8’s trap-handler sources. The header turns the arm64 simulator handler on for x64 hosts, but the build file leaves `android` out of its source list. | `./android-configure patch` before configuring | Source: missing sources confirmed, link not reached |
| N4 | `Temporal` is silently disabled; configure prints only a warning | Set `CARGO_BUILD_TARGET=aarch64-linux-android` and install that Rust target | Built (warning); fix untested |
| N5 | OpenSSL is built without assembly, because the script forces `--openssl-no-asm`. Crypto is slower. | Call `configure` directly without the flag | Built; fix untested |
| N6 | 32-bit arm fails: x64 assembly is compiled with `-m32`, then a Torque offset assertion fails | Pass `-m32` through `CC_host`; the second failure has no fix in the thread | [Reported](https://github.com/nodejs/node/issues/58975) |
| N7 | Termux adds `-latomic` for clang builds on Android | Same patch | Source |

### Runtime

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| N8 | `child_process.fork()` and `cluster` rely on `process.execPath`. In an embedded app that is not Node. | `worker_threads`, or ship a `libnode_exec.so` launcher | Source |
| N9 | `spawn` with `uid` or `gid` calls `setgroups`, `setgid`, `setuid`: the child is killed | Never pass them; Termux removes the code | Source |
| N10 | `process.getuid()` and the other credential functions are undefined | Guard the calls | Source |
| N11 | `os.cpus()` returns `[]` because `/proc/stat` is denied, so `os.cpus().length` pools get zero workers | `os.availableParallelism()` | Source |
| N12 | `os.tmpdir()` falls back to `/tmp`; libuv falls back to `/data/local/tmp`. Apps can use neither. | Set `TMPDIR` to the cache directory | Source |
| N13 | `dns.resolve*()` has no servers: c-ares needs Java setup that Node never calls | `dns.setServers()`, or use `dns.lookup()` | Source |
| N14 | IPv6 lookup of `localhost` fails on some devices | Use `::1` | Reported in Termux’s patch |
| N15 | `fs.link()` fails, which breaks hard-link package stores such as pnpm’s | Copy mode | Source |
| N16 | `fs.copyFile` clone flags hit a denied `FICLONE` ioctl | Termux compiles it out | Source |
| N17 | WASI `fd_readdir` is compiled out | Termux’s patch re-enables it | Source |
| N18 | WebAssembly uses explicit bounds checks because V8’s trap handler is off on Android. Memory-heavy code is slower. | None upstream | Source |
| N19 | Some native error output goes to logcat, not stderr | Read logcat | Source |

`io_uring` and `statx` are not problems: libuv already disables the first on Android and guards the second below API 30.

### Native addons

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| N20 | `gyp: Undefined variable android_ndk_path in binding.gyp` for every addon build | Define the variable, or patch `common.gypi` | [Reported](https://github.com/nodejs/node/pull/65459) |
| N21 | `process.platform` is `android`, so packages that ship only `linux-arm64` binaries find none | Build from source | Reported |
| N22 | glibc and musl prebuilt addons cannot load on Bionic | Rebuild with the NDK | Source |
| N23 | An addon cannot find Node-API symbols when Node is loaded as `libnode.so` | Link the addon against `libnode.so` | Source |
| N24 | Addons unpacked into app data load through `dlopen`, but any helper executable they spawn is denied | See P14 | Source |

## Python 3.15.3

Python compiles and links cleanly at API 37 with NDK r30 once the script’s NDK version is changed. The pain is missing standard library modules, app rules and wheels.

### Build

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| Y1 | **Blocker.** The official script is pinned to NDK 27.3.13750724 | Edit `Platforms/Android/android-env.sh` | Built |
| Y2 | **Blocker.** An unzipped NDK is not recognised, because the script looks for `package.xml` | Install with sdkmanager, or `touch package.xml` | Built |
| Y3 | **Blocker.** Plain `./configure --host=aarch64-linux-android`: `Cross compiling required --host=HOST-TUPLE and --build=ARCH` | Pass `--build` too | Built |
| Y4 | **Blocker.** The build machine’s Python must have the same minor version | Install 3.15 on the host | Built |
| Y5 | Without the script, configure picks up host libraries, then make fails: `'lzma.h' file not found`, `'ffi.h' file not found` | Set `PKG_CONFIG_LIBDIR` to the target prefix | Built |
| Y6 | Without the script, `ssl`, `hashlib`’s OpenSSL backend, `bz2`, `zstd` and `sqlite3` are missing | Supply the libraries; the script downloads them prebuilt | Built |
| Y7 | The default static build cannot load extension modules in an app | `--enable-shared --without-static-libpython` | Built (symbols) |
| Y8 | `_decimal` falls back to slow pure Python, even in the official build | `--with-system-libmpdec=no` | Built |
| Y9 | The JIT does not build: `invalid get_target value: 'aarch64-unknown-linux-android'` | None; closed as not planned | Built, [Reported](https://github.com/python/cpython/issues/140354) |
| Y10 | The upstream test app targets API 35, so 36 and 37 are not covered | Test it yourself | Source |

### Standard library

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| Y11 | `multiprocessing` is unusable, and importing `multiprocessing.synchronize` raises. This also hits joblib. | Threads or subinterpreters; Termux has a patch | Built, [Reported](https://github.com/python/cpython/issues/134634) |
| Y12 | Missing modules: `curses`, `readline`, `dbm.gnu`, `dbm.ndbm`, `tkinter` | None | Built |
| Y13 | No `venv`, `ensurepip` or on-device pip | Install packages at build time | Source |
| Y14 | `sys.executable` is empty when embedded, so `subprocess` on it fails | Run the code in-process | Source |
| Y15 | `os.setuid` and similar do not exist: `AttributeError`, not `PermissionError` | Guard with `hasattr` | Source |
| Y16 | `os.setgroups` still exists but seccomp blocks it, so it should kill the process | Never call it | Source, not run |
| Y17 | `os.link` always fails; `os.fork` is unsafe in a multithreaded app process | Copy; use threads | Source |
| Y18 | TLS verification finds no certificates: OpenSSL looks in `/usr/local/ssl` | Ship certifi and set `SSL_CERT_FILE` | Built (path) |
| Y19 | `zoneinfo` finds no time zone data | Bundle `tzdata` | Built, [Reported](https://github.com/python/cpython/issues/127801) |
| Y20 | `print()` goes to logcat, rate-limited | Redirect `sys.stdout` | Source |
| Y21 | `ctypes.util.find_library` searches only system directories | Load by name or full path | Source |
| Y22 | Locale is fixed to UTF-8; collation is unreliable | ICU | Source |
| Y23 | `TMPDIR` is set by the OS only from API 33 | Set it before startup | Source |
| Y24 | The C stack budget is smaller, so deep recursion fails sooner | Use a thread with a larger stack | Source |

### Packaging and wheels

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| Y25 | Extension names such as `_ssl.cpython-315-aarch64-linux-android.so` do not match `lib*.so` (see P16) | Ship as assets and extract, or rename with a custom finder | Source |
| Y26 | `zipimport` cannot load `.so` files | Custom importer using `base.apk!/lib/...` | Source |
| Y27 | 7 of 48 popular packages have Android wheels in their latest stable release | Build with cibuildwheel, or use Flet’s index | Source |
| Y28 | No Android wheel on PyPI in any release: pandas, scipy, cryptography, cffi, pydantic-core, pillow, lxml | Flet’s index has them, up to Python 3.14 | Source |
| Y29 | None in the latest release: torch, grpcio, tokenizers, orjson, psutil, scikit-learn, pyarrow, polars. numpy has wheels in 2.6.0rc1 only. | Build or wait | Source |
| Y30 | Rust extensions must link libpython explicitly, and cargo ignores `LDFLAGS` | `PYO3_CROSS_LIB_DIR` plus `RUSTFLAGS` | Source |
| Y31 | Fortran packages: cibuildwheel’s flang is for NDK r27c and rejects a different clang | Stay on r27c for those | Source, not run |
| Y32 | 32-bit is unofficial, and cibuildwheel skips it | Termux or Flet | Source |

## Go 1.27.5

Go is the easiest of the three to compile: `GOOS=android GOARCH=arm64` works without an NDK. It breaks at runtime, mostly because it bypasses libc. Binaries ran under an emulated CPU against the real Android 17 QPR2 linker and libc.

### Build matrix

| Target | No cgo, default | cgo, default (PIE) | cgo, `c-shared` | cgo, `c-archive` |
| --- | --- | --- | --- | --- |
| android/arm64 | Works | Works | Works | Unsupported |
| android/arm, amd64, 386 | Fails: needs cgo | Works | Works | Unsupported |

### Build

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| G1 | `-buildmode=exe` with cgo builds, then dies: `Android only supports position-independent executables` | Drop the flag | Built |
| G2 | `-buildmode=exe` without cgo: `missing Go type information for global symbol .dynsym` | Drop the flag | Built |
| G3 | No `c-archive`, so Go cannot be merged into your JNI library | `c-shared` | Built |
| G4 | No `-race`, `-msan` or `-asan` | Run them on linux/arm64 | Built |
| G5 | `GOOS=linux` with NDK clang fails on `C.getnameinfo` types and `-lpthread` | `GOOS=android` | Built |
| G6 | Forgetting `CC` uses the host gcc: `no such instruction: 'ldp x21,x22,[sp,'` | Set `CC` to NDK clang | Built |
| G7 | A static cgo binary fails: `unable to find library -llog` | Link dynamically | Built |
| G8 | `c-shared` output has no `SONAME` | `-extldflags=-Wl,-soname,libfoo.so` | Built; fix untested |

### Loaded as a library

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| G9 | **Two Go libraries in one process crash** when called from the same thread: `fatal error: bad sweepgen in refill` | One Go library per app | Built |
| G10 | The library sees no environment and fake arguments, so `GODEBUG` is ignored; `GOGC` and `GOMEMLIMIT` should be too | Pass values in; use `debug.SetMemoryLimit` | Built (`GODEBUG`) |
| G11 | `dlclose` never unloads the library | Plan for it | Built |
| G12 | Loading replaces the `SIGSEGV` and `SIGURG` handlers; a second Go library replaces the first’s | Load before crash reporters, then test | Built; fix untested |
| G13 | Panics can appear in logcat without a Go stack | Recover and log them yourself | Source |

### Runtime

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| G14 | `net.Interfaces()`: `netlinkrib: permission denied` on Android 11+ | Pass interfaces from Java, or the `anet` module | Source, [Reported](https://github.com/golang/go/issues/40569) |
| G15 | DNS without cgo tries localhost: `lookup example.com on [::1]:53` | Enable cgo, or a custom `net.Resolver` | Built |
| G16 | `time.Local` is always UTC, even with `TZ` set | Read the zone from Java and assign it | Built |
| G17 | Certificates come from `/system`, not the updatable store | Bundle roots, or verify through Java | Source |
| G18 | `os.TempDir()` is `/data/local/tmp`; `UserHomeDir()` is `/sdcard`; `UserCacheDir()` errors | Set `TMPDIR`, `HOME` and `XDG_*` | Built |
| G19 | `user.Current()` returns a dummy; `user.LookupId`: `not implemented on android` | Avoid | Built |
| G20 | A `GOOS=linux` binary dies in `exec.LookPath` on `faccessat2` | `GOOS=android` | Built with a simulated filter |
| G21 | 32-bit builds are killed on `futex_time64` on Android 8 to 10 with newer kernels | Termux’s patch | [Reported](https://github.com/golang/go/issues/83366) |
| G22 | Atomics use the slow path: a Samsung S9+ workaround disables the fast instructions on all Android devices | None | Source |
| G23 | `GOMEMLIMIT` covers only Go’s memory, while Android’s limiter counts the whole process | Set it well below the limit | Source |

### Tooling

| # | What breaks | Fix | Evidence |
| --- | --- | --- | --- |
| G24 | gomobile: `missing golang.org/x/mobile dependency` | `go get golang.org/x/mobile/bind` | Built |
| G25 | gomobile reverse bindings: `package Java/java/lang/System is not in std` | Hand-written JNI | Built |
| G26 | `anet` fails to link: `invalid reference to net.zoneCache` | `-ldflags=-checklinkname=0` | Built |
| G27 | `go-sqlite3` without cgo compiles, then fails at first use | Enable cgo | Built |
| G28 | The Go toolchain runs on Android, but the binaries it produces cannot be run from app data (P14) | Termux’s approach | Built; restriction from Source |
