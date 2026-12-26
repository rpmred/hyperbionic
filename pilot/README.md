# ARM64 phone pilot

This comparison harness is a research artifact. The [extra phase experiment](diagnostics/README.md) uses a separate build. See the [engineering plan](../SOLUTION.md) for the future single repository.

One local, non-debuggable, self-instrumenting APK. It has no launcher, Android permission requests or network dependency at runtime. Use trusted test inputs only. The app contains the two experimental runtimes, so keep it private. See the [review](../REVIEW.md) for measurements and limits.

### Build

From the workspace root on the build Mac, use Android SDK 37, build-tools 36.0.0, NDK 28.2.13676358, OpenJDK 21, Zig 0.16.0, Go 1.26.3, Python 3, Make, bsdtar and zip. The scripts cross-compile and inspect files. Only the phone runs the workload. The [four pinned sources](../REVIEW.md#source-checkouts) are already checked out here. For a fresh workspace only TAWC needs a source checkout.

```sh
git clone https://github.com/wmww/tawc.git references/tawc
git -C references/tawc checkout --detach dbbb0028b95c229b61c32f65f5d3138e68b210e1
bash pilot/build.sh
```

[inputs.json](inputs.json) pins Shroot and five Debian packages by SHA-256. [fixture.py](fixture.py) builds an offline subset without running package scripts. The build verifies the APK signature and alignment. [preflight.py](preflight.py) checks the packaged static control against its guest copy, the expected interpreter links, the ARM64 dependency graph and required version nodes. It only accepts this fixture layout. It does not resolve plugins, runtime symbol binding or arbitrary search paths. The local signing key under `.work/` is disposable. Never use it to distribute an app.

### Run on an authorized physical ARM64 phone

Select the intended phone with ANDROID_SERIAL when several devices are connected. Use a stock Android 17 phone for this protocol. The pilot declares minimum SDK 34. This is separate from the planned direct SDK. ADB only installs the signed package and drives instrumentation. Check the logged UID, fingerprint, SDK and target. Keep the device in the same power state throughout. No root, settings changes, special app grants or emulator required.

```sh
adb install --no-incremental -r .work/pilot.apk
mkdir -p .work/runs
for engine in tawc shroot; do
    adb shell am instrument -w -e engine "$engine" -e pairs 0 dev.hyperbionic.pilot/.Pilot > ".work/runs/$engine-setup.txt"
    grep -q '^INSTRUMENTATION_RESULT: failures=0' ".work/runs/$engine-setup.txt" || break
    adb shell am instrument -w -e engine "$engine" -e pairs 30 dev.hyperbionic.pilot/.Pilot > ".work/runs/$engine-cold.txt"
done
python3 pilot/report.py .work/runs/tawc-cold.txt .work/runs/shroot-cold.txt
```

Each engine gets an app-private directory keyed by the archive digest. The first run stages the trusted TAR, compiles a C program and checks the fixtures. Further runs verify the saved program before recompiling. Reinstalling with `-r` retains data. The direct path spawns the packaged static ARM64 program. The Linux paths run those same bytes in their respective workspaces. The fixed command list accepts no arbitrary command string.

### Audit existing evidence

```sh
python3 pilot/test_report.py
python3 pilot/test_preflight.py  # requires the built APK and NDK
python3 pilot/report.py results/tawc-cold.txt results/tawc-repeat.txt results/shroot-cold.txt results/cold.txt
```

Report exit codes are 0 for all cases within budget, 1 for a measured breach and 2 for invalid evidence. A breach is expected in these captures. Pair −3 checks saved output, −2 covers function and setup, −1 warms each path and 0 onward are the timed pairs. Each positive-length run for scoring needs a previous successful setup. The original Shroot-only APK omitted the engine and archive digest fields. Its records are retained separately in `results/cold.txt` and `results/first-boot.txt`.

This is a fixed-fixture diagnostic. The timing starts before opening the log and ends after reading and checking the output, including process startup and wait. APK launch, rootfs provisioning, setup, status transmission and thermal reads are outside it. Output checks handle short records only. The cancellation probe terminates a single waiting command. Descendant cleanup, app death, reboot, sustained sessions, power and memory require separate tests.
