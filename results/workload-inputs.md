# Workload artifact inspection · 26 December 2026

[Engineering plan](../SOLUTION.md#required-workload-matrix) · [Issue map](../COVERAGE.md) · [Existing phone results](../REVIEW.md)

This is a static inspection of the exact ARM64 workload inputs. The files are cached under `.work/research-inputs/`. No package scripts or inspected executables were run. These checks do not qualify a workflow.

| Workload | Observed in the verified archive | Impact on the matrix |
| --- | --- | --- |
| [Node.js 26.15.1](https://nodejs.org/dist/v26.15.1/SHASUMS256.txt) | The ARM64 Linux executable requests `/lib/ld-linux-aarch64.so.1` and eight shared objects. The pilot image lacks `libatomic.so.1` and `libstdc++.so.6`. With two additional Debian packages staged separately, all nine ELF objects including Node have their declared dependency and version requirements accounted for. | This establishes a viable Linux dependency set. Runtime loading, child execution, addons and installation still require testing. The Linux archive gives no evidence of an Android source build. |
| [CPython 3.15.3](https://www.python.org/downloads/release/python-3153/) | The Android ARM64 archive is an embedding package. Its generated `_sysconfigdata__android_aarch64-linux-android.py` marks `MODULE__SQLITE3_STATE` as `yes`, and `MODULE__MULTIPROCESSING_STATE` and `MODULE__POSIXSHMEM_STATE` as `missing`. The SQLite extension depends on `libsqlite3_python.so` and `libpython3.15.so`. | Y11 remains blocked for a standard process pool using this Android artifact. Pure Python package files do not establish native support. Keep the Android embedding and full Linux process-pool results separate. |
| [Go 1.27.5](https://go.dev/dl/?mode=json&include=all) | Linux ARM64 `go/bin/go` is an AArch64 ET_EXEC with no interpreter or DT_NEEDED entries. The distribution includes the compiler, linker and cgo tool. | A static entry point does not establish that the toolchain can launch helpers, resolve a C toolchain or run its output. Retain G28 as a separate test. |
| [SQLite 3.55.0](https://www.sqlite.org/download.html) | The amalgamation archive contains `shell.c`, `sqlite3.c`, `sqlite3.h` and `sqlite3ext.h`. | This provides a common CLI and library source for a matched build. A loadable extension fixture is still required. |

## Verified inputs

The following digests matched the downloaded archives. Values are SHA-256 except SQLite, which uses the upstream SHA3-256 digest. The Debian values matched the cached Debian ARM64 package index. These are content checks, without an independent signature audit.

| Artifact | Digest |
| --- | --- |
| [Node](https://nodejs.org/dist/v26.15.1/node-v26.15.1-linux-arm64.tar.xz) | `47740c479c839dec174bfffccda8207540211c4d33031759fa168472f2fa6420` |
| [Python](https://www.python.org/ftp/python/3.15.3/python-3.15.3-aarch64-linux-android.tar.gz) | `d15c5fd798d5e159754a75ac7a20af3915a6204f2afa49fbc82b49eb367dbdeb` |
| [Go](https://go.dev/dl/go1.27.5.linux-arm64.tar.gz) | `6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb` |
| [SQLite](https://www.sqlite.org/2026/sqlite-amalgamation-3550000.zip) | `d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214` |
| [Debian libatomic1](https://deb.debian.org/debian/pool/main/g/gcc-14/libatomic1_14.2.0-19_arm64.deb) | `7ccff90234484bf21ae5ecb79d25b6a84b2f4038f65dd139085b2e3a937cd8dc` |
| [Debian libstdc++6](https://deb.debian.org/debian/pool/main/g/gcc-14/libstdc++6_14.2.0-19_arm64.deb) | `6669b0c52a2e7c6af9adfdabce3ff6e286065cdfbc7b85280862b5f799daebee` |

## Scope of verification

The Node check used NDK llvm-readelf and the [existing pilot inspector](../pilot/preflight.py) to compare required version nodes with provider definitions recursively. The search used the pilot Debian root and a separate directory containing the two extra packages. The APK and its private image were unchanged. This check cannot predict individual symbol binding, runtime plugin discovery or dynamic dependencies opened after launch.

A separate scan of the original dual-engine pilot APK and its embedded filesystem found 287 regular ELF64 executable or shared-object entries with loadable segments. All had load alignment of at least 16 KiB, matching file and virtual offsets modulo 16 KiB, and no segment overlap after rounding to that size. The count includes the static probe in both locations. It excludes on-device generated output and the new archives above. A physical 16 KiB phone remains required for qualification.
