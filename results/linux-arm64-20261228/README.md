# Linux ARM64 reference on Apple Virtualization

The [project capture](projects.jsonl) uses the Xiaomi APK filesystem. Its SHA-256 is `52d54d70507eb60df09b9cacc8bd09ed801ab9b4cea08343485a5f7984aa2b03`. The separate source build uses the Pixel APK filesystem, `02bfe289af72fb656e016aa48e821d336f7e51939ec4739199076da1f61f1dfb`. Both ran on ext4 with Linux 6.18.15 and 4 KiB pages. The guest had no external network. The Mac hosted the VM and collected stdout.

Apple container 1.2.2 reported two CPUs and 8,192 MiB. The guest exposed three logical CPUs including the extra CPU for the VM. The CPU quota was 200,000 µs per 100,000 µs and the memory limit was 8,589,934,592 bytes. The [runner](baseline.py) also restricted itself and its children to logical CPUs 0 and 1.

## Node source build and Webpack

The [source capture](source.jsonl) records 15 successful slices totaling 6,098.72 seconds (1 h 41 min 39 s). The resulting Linux ARM64 Node v26.15.1 binary ran Webpack 5.101.3 on Monaco 0.52.2. The link and bundle records agree on the executable SHA-256. Webpack reported 19.035 seconds for 1,195 modules and 204 assets with zero warnings. The outer process took 19.892 seconds.

This was a functional run with a mid-build intervention. GCC 14.2 required [one Ada translation unit](../detached-20261228/vm-command.txt) to use `-O2`. That work overlapped a timed slice and the flag change was in place by slice 10. For a fresh repeat, apply the [preparation recipe](../../experiments/detached/node/prepare.sh) inside the source chroot before running the source loop. Record preparation separately. The original source image alone does not include that fix.

## What was measured

The runner uses the manifest's arguments and environment inside a plain Linux chroot. Its monotonic timer includes process creation, stdout and stderr collection and waiting for exit. Checking exit status and expected stdout happens after the timer. Filesystem extraction, VM startup and Python runner startup are outside the measurement. Each project runs once on a fresh filesystem, then again with caches intact. The saved programs run after that. Each of the last three probes has a warmup numbered −1 and 60 measured launches.

The [Xiaomi comparison](../xiaomi-20261228/README.md) includes Android dispatch, supervision, verification and cleanup. Hardware, OS, storage, cache history and timing boundaries differ. Use this reference for elapsed times. Use the paired controls inside the Android application to decide whether Hyperbionic meets the 8% target and 10% ceiling.

## Repeat with a trusted APK

Run from the repository root with a prebuilt APK from this checkout and the local Alpine ARM64 image. The original host used Alpine digest prefix `0a7a2808dd99` and extracted both filesystems into separate directories in one container, serially. The following runs one image in a fresh container. Use the matching source experiment APK and `mode=source` to run the [Node source experiment](../node-pixel-20261227/README.md). A normal checkout only builds the projects APK.

```sh
set -eu
apk=.build/hyperbionic.apk
mode=projects
input=$(mktemp -d "$PWD/.work/baseline.XXXXXXXX")
unzip -p "$apk" assets/rootfs.tar.gz > "$input/rootfs.tar.gz"
unzip -p "$apk" assets/manifest.json > "$input/manifest.json"
cp results/linux-arm64-20261228/baseline.py "$input/"
python3 - "$input" <<'PY'
import hashlib, json, pathlib, sys
p = pathlib.Path(sys.argv[1])
with (p / "rootfs.tar.gz").open("rb") as f:
    assert hashlib.file_digest(f, "sha256").hexdigest() == json.loads((p / "manifest.json").read_text())["image"]
PY
container system start
container run --rm --arch arm64 --cpus 2 --memory 8G --network none \
  --cap-add SYS_ADMIN --mount "type=bind,source=$input,target=/inputs,readonly" \
  alpine:latest sh -ec '
    test "$(cat /sys/fs/cgroup/cpu.max)" = "200000 100000"
    test "$(cat /sys/fs/cgroup/memory.max)" = "8589934592"
    mkdir /hb
    tar -xzf /inputs/rootfs.tar.gz -C /hb
    mount --bind /proc /hb/proc
    mount --bind /dev /hb/dev
    cp /inputs/baseline.py /inputs/manifest.json /hb/tmp/
    chroot /hb /opt/python/bin/python3 -I /tmp/baseline.py /tmp/manifest.json "$1"
  ' sh "$mode" > "$input/$mode.jsonl"
echo "$input/$mode.jsonl"
```

The mount capability is for the guest's own proc and device filesystems. Only the staged input directory is shared from the host, read-only. Keep raw records from interrupted and failed sessions separate.
