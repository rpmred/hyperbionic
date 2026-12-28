#!/bin/sh
set -eu
# Run from the repository root with the prebuilt app image.
container run --rm --arch arm64 --cpus 2 --memory 8G --network none \
  --cap-add SYS_ADMIN --mount "type=bind,source=$PWD/.build/assets,target=/image,readonly" \
  --mount "type=bind,source=$PWD/experiments/pong,target=/inputs,readonly" \
  alpine:latest sh -ec '
    test "$(cat /sys/fs/cgroup/cpu.max)" = "200000 100000"
    test "$(cat /sys/fs/cgroup/memory.max)" = "8589934592"
    mkdir /hb
    tar -xzf /image/rootfs.tar.gz -C /hb
    mount --bind /proc /hb/proc
    mount --bind /dev /hb/dev
    cp /inputs/*.cjs /hb/tmp/
    for i in 1 2 3; do
      chroot /hb /opt/python/bin/python3 -I -c "import os; os.sched_setaffinity(0,{0,1}); os.execv(\"/opt/node/bin/node\",[\"node\",\"/tmp/test.cjs\"])"
    done
  '
