# Building Node.js on the Pixel inside Hyperbionic

**Last confirmed checkpoint on 27 December 2026** — 1,537 of 4,391 Ninja steps completed. ADB lost the Pixel during the next session at 11:57 UTC. That session has a header only. Its outcome is unknown. The compiler has yet to report a linked executable and the Webpack run is pending.

## What ran

- A physical Pixel 11 Pro XL running Android 17 (API 37) ran the Linux route as app UID 10618. The Mac packaged inputs and drove instrumentation. The app ran GCC 14.2.0, Python 3.15.3 and Ninja 1.12.1 on the phone.
- The [configuration log](phone-20261227-105609Z/project.node-source.txt) shows the initial separate configuration check. The combined build and workload APK then configured the same sources in its own generation. It uses Hyperbionic commit `41051ce` plus two imported projects.
- The source was [node-v26.15.1.tar.xz](https://nodejs.org/dist/v26.15.1/node-v26.15.1.tar.xz). The SHA-256 from the release checksums and the archive matched on the Mac and inside the phone. The [build script](build.sh) selects GCC with `-O1`, disables Temporal and LIEF, and runs the Release target with three Ninja workers. This configuration differs from upstream release binaries.
- The [progress records](progress.jsonl) cover eight complete sessions, about 54 minutes of app time. The build intentionally interrupts Ninja before the host's ten-minute deadline so that the next session can resume. Every confirmed session resumed with the expected remaining step count. The last confirmed output was V8's `parse-info.o`. The app reported thermal status 0 or 1 at each checkpoint.
- The combined APK SHA-256 is `b299258bd9896279ab64e4497ee84ace59e82a308d8eeab83f0397aa9dca1088`. The [interrupted capture](phone-20261227-115214Z/device.json) identifies the APK and image. Preserve the app data and that exact image to retain the build.

## Resume on the same Mac and Pixel

The original workspace includes the installed APK's matching build tree. With the phone connected and USB debugging authorized, the following command checks for an active worker and verifies the APK before resuming. Run only one driver. If Hyperbionic reports quarantine, inspect the interrupted workspace before proceeding. Clearing app storage would erase the phone's build output.

```sh
cd /Users/mac/hyperbionic/.work/main-merge.XIeiaV
python3 .cache/pixel-node/resume.py
```

The driver waits for Ninja to link `/work/projects/node-source/node-v26.15.1/out/Release/node`, checks its version, architecture and path, and records the binary hash. It then invokes the [Webpack workload](monaco.sh) with that explicit executable. The workload bundles Monaco Editor 0.52.2, its editor worker and its TypeScript worker in production mode with Webpack 5.101.3 and Terser. It checks generated JavaScript syntax and reports module and asset counts, wall time, peak RSS and hashes. The driver requires the binary hash to match. The [dependency lock](package-lock.json) describes the offline inputs. The app has no network permission.
