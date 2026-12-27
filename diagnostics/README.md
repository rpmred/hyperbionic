# Pixel cost investigation

[Measurements and investment decisions](../docs/performance.md) · [Prerequisites](../docs/implementation.md)

The diagnostic build uses package `dev.hyperbionic.cost` with its own UID, worker and workspace. It leaves `dev.hyperbionic.lab` installed. Only run trusted fixtures. Never use the diagnostic marker experiments for user projects. They deliberately relax recovery to measure individual costs.

Build and verify the lab first. Select an authorized physical ARM64 phone with enough space for another copy of the full image. The commands below use the same local build tools and research key. No timed workload runs on the build host.

```sh
./hb build --offline
./hb verify
python3 diagnostics/cost.py build
python3 diagnostics/cost.py run hostcost --serial "$ANDROID_SERIAL"
for suite in detail vdetail spawncost batch scratch storage slots
do
    python3 diagnostics/cost.py run "$suite" --serial "$ANDROID_SERIAL" --no-install
done

python3 diagnostics/cost.py full
python3 diagnostics/cost.py qualify --pairs 60 --serial "$ANDROID_SERIAL"
python3 diagnostics/cost.py run direct --pairs 60 --serial "$ANDROID_SERIAL" --no-install
python3 diagnostics/cost.py run linux --pairs 60 --serial "$ANDROID_SERIAL" --no-install
```

The small build includes the static probe, TAWC, a second timing binary and a minimal file tree. The full build uses the lab's existing Linux image and jobs. Both use a diagnostic copy of the Android sources. [cost.py](cost.py) inserts timestamps into that copy and links [stamps.c](stamps.c) to observe spawn and reaping. The flag is selected in the worker thread and applies to Bionic's own spawn call. No diagnostic source is linked into the regular APK. The compact APK evolved during testing. The historical captures retain each build hash and expected sequence. The full diagnostic APK rebuilt byte-identically on the same host and key.

The captures below timed the app as it was on 26 December 2026, with one marker file per job. The app now keeps a [checksummed record](../app/src/dev/hyperbionic/lab/Journal.java), and `storage` times that record against the old marker sequence. The changed diagnostics compile and have not run on a phone.

## Replay the evidence

```sh
python3 diagnostics/test_report.py
python3 diagnostics/report.py results/phone-20261226-19{0434,0556,0724,0731,0849,1028,1124,1146,1227,1323}Z
```

The brace expansion works in Bash and Zsh. The report returns 1 for the recorded cap failures. A 2 indicates invalid data. The diagnostic tables are median/p95 in milliseconds. Use `./hb report` for the regular lab captures. The two apps have different identities.

| Capture suffix (UTC) | Suite | What changed |
| --- | --- | --- |
| [190434Z](../results/phone-20261226-190434Z/hostcost.txt) | hostcost | Bare control, managed direct without marker, managed direct with marker, Linux with marker |
| [190556Z](../results/phone-20261226-190556Z/detail.txt) and [190724Z](../results/phone-20261226-190724Z/vdetail.txt) | detail and vdetail | Internal file and child phases with the ordinary and alternate launcher in separate runs |
| [190731Z](../results/phone-20261226-190731Z/spawncost.txt) | spawncost | Eight conditions interleaved, with and without the Bionic flag |
| [190849Z](../results/phone-20261226-190849Z/device.json), [191124Z](../results/phone-20261226-191124Z/direct.txt), [191146Z](../results/phone-20261226-191146Z/linux.txt) | full and repeats | The alternate launcher on every route, production workloads, recovery markers and paired scoring |
| [191028Z](../results/phone-20261226-191028Z/batch.txt) | batch | One RPC with 1, 4 or 16 verified walks. Compare marker per walk, per group, Linux per group and direct control |
| [191227Z](../results/phone-20261226-191227Z/scratch.txt) | scratch | All four routes use the alternate launcher. Only fixed read-only probes use the marker-free managed variant |
| [191323Z](../results/phone-20261226-191323Z/storage.txt) | storage | 300 pairs of marker and two-page writes without child processes |
| Pending | slots | 60 balanced blocks per operation with four direct conditions, including two-page writes around the live child |

The prefix `v` requests `POSIX_SPAWN_USEVFORK` in the small build. `plain` retains managed launch and cleanup while skipping the marker for a disposable probe. The Williams order balances each variant's position and previous variant within blocks. Exclude one first observation per condition. Detail rotates operation order and alternates the direct/Linux route order. Raw timestamps are nanoseconds. The eight offsets in `stamps` correspond to worker entry, prepared arguments, before JNI, spawn entry, spawn return, reap, JNI return and marker completion. They share the request's elapsed realtime origin. `wait` spans spawn return to reap, which can include startup. `spawnCPU` only measures the calling thread. The storage experiment's reported phase times exclude its deliberate half-second pause.
