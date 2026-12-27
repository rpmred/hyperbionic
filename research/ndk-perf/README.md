# Android guest runtime and performance experiments

These experiments came from [ndk-perf-base](https://github.com/maceip/ndk-perf-base/tree/45b58e3ef00d22f62779c405b06f1700eb15521a). The Hyperbionic APK build ignores this directory. See [engine design](../../docs/engine.md) for the code that ships in Hyperbionic and [Pixel results](../../results/pixel-20261227.md) for its measurements.

## Build the Android library

From this directory, use JDK 21, Android SDK 37.2, NDK 31.0.16996043 and CMake 4.4.5. The local wrapper pins the Gradle version for this project.

```sh
./gradlew :guest-runtime:assembleDebug :guest-runtime:assembleRelease :guest-runtime:assembleDebugAndroidTest
```

The AARs are in `guest-runtime/build/outputs/aar/`. To run instrumentation on a dedicated arm64 or x86_64 Android 11+ test device, select it with `ANDROID_SERIAL` and run `./gradlew :guest-runtime:connectedDebugAndroidTest`.

## Revisit a benchmark

- [Project patches](project-patches/README.md) records upstream versions, measurements and licensing for TAWC, Android-on-Linux, BionicX and DroidNative. Use separate checkouts of the cited versions. The [original path-walk patch](../../patches/tawcroot-path-walk.patch) is superseded by changes already in the Hyperbionic engine.
- [measuring](measuring/) contains the original build, VM and workload scripts. [phone](phone/) contains later device runs, including the comparison between fresh and persistent engines. [warm_glibc](warm_glibc/) exercises warm startup under glibc.
- These are historical scripts from six commits ending at `wip/measuring-scripts` revision `3547d2f`. Each import commit lists its source revision. The original host workspace, sysroots, upstream checkouts and device fixtures are external inputs.
- Read each script before use. Some replace installed test APKs or clear scratch data. Use a disposable workspace and test device. Set `PERF_SCRATCH` to an absolute workspace path without spaces and `ANDROID_SERIAL` to the device selected from `adb devices`. The VM example also needs a local mount path. Scripts referring to `$PERF_SCRATCH/phone` expect the executable helper from the corresponding snapshot.

The [source license](LICENSE) accompanies the imported project. The patch directories retain the individual projects’ licenses.
