#!/system/bin/sh
# run.sh <engine> <command...>: like the app's Proot.kt, as the guest user. ROOT=1: as the emulated root.
R=/data/local/tmp/gr-droidnative
p=$1; shift
id=--change-id=1000:1000; [ -n "$ROOT" ] && id=-0
export PROOT_LOADER=$R/loader PROOT_TMP_DIR=$R/tmp PROOT_L2S_DIR=$R/rootfs/.l2s PATH=/system/bin ANDROID_ROOT=/system ANDROID_DATA=/data
mkdir -p $PROOT_L2S_DIR
exec $R/$p --kill-on-exit --link2symlink --sysvipc -L $id --rootfs=$R/rootfs --cwd=${DIR:-/root} \
  --bind=/dev --bind=/proc --bind=/sys --bind=/dev/urandom:/dev/random --bind=/proc/self/fd:/dev/fd \
  --bind=/proc/self/fd/0:/dev/stdin --bind=/proc/self/fd/1:/dev/stdout --bind=/proc/self/fd/2:/dev/stderr \
  --bind=$R/shm:/dev/shm --fuse \
  /usr/bin/env -i HOME=/root USER=root TERM=dumb LANG=C.UTF-8 PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin TMPDIR=/tmp "$@"
