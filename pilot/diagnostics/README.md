# Planning experiment on the physical Pixel

[Decision and measurements](../../REVIEW.md#cost-inside-a-running-process) · [Baseline build requirements](../README.md)

From the workspace root, `python3 pilot/diagnostics/analyze.py` reproduces the numbers from the two saved captures. It checks ordered pairing, warmup exclusion, successful results, matching device and fixture metadata, thermal status and each phase's output. No timed workload runs on the build machine.

For a new capture, build the baseline first. The diagnostic script compiles a separate copy of the pilot under `.work/diagnostic`. It reuses the local pilot signing key, package name and pinned inputs. It adds timing inside one process and a fixed two-object build and plugin fixture. Use an authorized physical ARM64 device selected with ANDROID_SERIAL. Run from the repository root.

```sh
bash pilot/diagnostics/build.sh
adb install --no-incremental -r .work/diagnostic/.work/pilot.apk
adb shell am instrument -w -e engine tawc -e pairs 0 dev.hyperbionic.pilot/.Pilot > .work/diagnostic-build.txt
adb shell am instrument -w -e engine tawc -e pairs 60 dev.hyperbionic.pilot/.Pilot > .work/diagnostic-phases.txt
adb install --no-incremental -r .work/pilot.apk
python3 pilot/diagnostics/analyze.py .work
```

The baseline APK was restored after the recorded run and its installed SHA-256 verified. Reinstalling keeps the private test workspaces. Only the extra diagnostic APK uses the alternate static probe. No reference checkout is modified.

To reproduce the isolated production build on the original Mac toolchain after the baseline and diagnostic builds, use a fresh destination. The source subset is sufficient for the upstream production target. Test targets have extra dependencies.

```sh
set -e
dest=$(mktemp -d "$PWD/.work/isolation.XXXXXX")
git -C references/tawc archive dbbb0028b95c229b61c32f65f5d3138e68b210e1 tawcroot/src tawcroot/include tawcroot/Makefile | tar xf - -C "$dest"
llvm="$HOME/Library/Android/sdk/ndk/28.2.13676358/toolchains/llvm/prebuilt/darwin-x86_64/bin"
(cd "$dest" && make -s -j4 -f tawcroot/Makefile ABI=aarch64 NDK_BIN="$llvm" OUT="$dest/out" PROD_CC_STAMP= PROD_LD_STAMP= tawcroot)
for apk in .work/pilot.apk .work/diagnostic/.work/pilot.apk; do
    unzip -p "$apk" lib/arm64-v8a/libtawcroot.so | cmp - "$dest/out/libtawcroot.so"
done
```
