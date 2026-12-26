# Linux guest experiment · 26 December 2026

**Historical experiment.** Full-system emulation has been ruled out. This record is excluded from the [native design](SOLUTION.md) and from all mobile performance estimates.

**What passed.** One Linux arm64 guest ran all checks as UID 1000 with networking off. No runtime source, loader or application package was patched. The outer host was an Apple Silicon Mac running QEMU 11.0.2 with TCG explicitly selected. This checks the proposed guest ABI only. It gives no evidence about the Android port, Play acceptance, phone speed, persistence, isolation or battery cost.

## Serial result

Captured from the final run. Terminal colors and command echoes removed. The host clock measured 2.91 seconds to the boot shell and 7.80 seconds to completion on this run. One sample, including serial interaction, cannot predict product latency.

```text
uid=1000 gid=1000
Linux (none) 6.12.117+deb13-arm64 #1 SMP Debian 6.12.117-1 (2026-11-12) aarch64 GNU/Linux
cpu  48 0 270 0 0 0 0 0 0 0
      2 -rw-r--r--    2 1000     1000             6 Dec 26 12:18 in
      2 -rw-r--r--    2 1000     1000             6 Dec 26 12:18 out
child-pid=145
linux
ffff9cbc0000-ffff9cd5c000 r-xp 00000000 00:02 1266                       /usr/lib/aarch64-linux-gnu/libc.so.6
GO go1.26.3 linux/arm64 temp=/tmp/hb3126871692 child=aarch64
NODE v26.15.1 linux 1 aarch64

PYTHON 3.13.5 (main, Aug 10 2026, 12:06:59) [GCC 14.2.0] b'aarch64\n' (42,)
POOL [42, 7]
WORKER 42
checks-complete
```

The two files share inode 2 and a link count of two. A copied executable ran in guest temporary storage. Node saw one virtual CPU, spawned a command and ran a worker. Python ran a subprocess, queried SQLite and used a process pool. A Go program made a temporary directory and launched a command. Only Node matches the brief's exact version. The Python and Go builds are controls. The Go compiler ran on the Mac.

## Inputs and procedure

1. Use the [Debian arm64 installer](https://deb.debian.org/debian/dists/stable/main/installer-arm64/20250803+deb13u8/images/netboot/debian-installer/arm64/) kernel and initrd. Use the [Node Linux arm64 tarball](https://nodejs.org/dist/v26.15.1/) and the Debian packages below from [Debian's archive](https://deb.debian.org/debian/). The verified hashes below identify the tested inputs if the mirror changes.
2. In an empty temporary directory, copy the contents of each package's `data.tar.*` under `./usr/` into `extra/usr/` preserving paths and symlinks. Place the tarball's `bin/node` at `extra/usr/bin/node` with execute permission. Save the two samples below as `demo.go` and `extra/checks.sh`.
3. With Go 1.26.3, BSD cpio, Python 3 and QEMU on the host, build the test program and append an aligned newc archive to the installer initrd. Start the guest in a disposable terminal. There is no host directory share or network. Send the guest setup commands at its shell prompt, then terminate the emulator after the completion marker.

```sh
GOOS=linux GOARCH=arm64 GOTOOLCHAIN=local GOPROXY=off go build -o extra/usr/bin/godemo demo.go
cp initrd.gz combined
python3 -c 'f=open("combined","ab"); f.write(bytes(-f.tell()%4)); f.close()'
(cd extra && find usr checks.sh | cpio -o -H newc) >> combined
qemu-system-aarch64 -machine virt -cpu max -accel tcg -smp 1 -m 768M -nodefaults -display none -monitor none -serial stdio -nic none -no-reboot -kernel linux -initrd combined -append 'console=ttyAMA0 rdinit=/bin/sh quiet rootfstype=ramfs panic=-1'
```

**Guest setup** uses the installer shell as PID 1 to mount filesystems, then drops privileges before the checks. The production design uses normal guest init and an unprivileged session supervisor.

```sh
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
mount -t proc proc /proc && mount -t sysfs sys /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/shm && mount -t tmpfs tmpfs /dev/shm
mkdir -p /dev/pts && mount -t devpts devpts /dev/pts
chmod 1777 /tmp /dev/shm
python3.13 -c 'import os;os.setgroups([]);os.setgid(1000);os.setuid(1000);os.execv("/bin/sh",["sh","-e","/checks.sh"])'
```

**Guest checks** in `extra/checks.sh` run with `sh -e`.

```sh
id
uname -a
head -1 /proc/stat
echo linux > /dev/shm/in
ln /dev/shm/in /dev/shm/out
ls -li /dev/shm
cp /usr/bin/busybox /tmp/busybox
/tmp/busybox sh -c 'echo child-pid=$$; cat /dev/shm/out'
grep 'libc.so.6' /proc/self/maps | head -1
/usr/bin/godemo
node -e 'console.log("NODE", process.version, process.platform, require("os").cpus().length, require("child_process").execFileSync("/bin/uname",["-m"]).toString())'
python3.13 -c 'import sys,subprocess,sqlite3;print("PYTHON",sys.version,subprocess.check_output(["uname","-m"]),sqlite3.connect(":memory:").execute("select 42").fetchone())'
python3.13 -c 'from multiprocessing import Pool; import os; p=Pool(2); print("POOL",p.map(abs, [-42,-7]));p.close();p.join()'
node -e 'const {Worker}=require("node:worker_threads");new Worker("require(\"node:worker_threads\").parentPort.postMessage(6*7)", {eval:true}).on("message",m=>console.log("WORKER",m))'
echo checks-complete
```

**Go workload** in `demo.go` uses only the standard library.

```go
package main

import (
	"fmt"
	"os"
	"os/exec"
	"runtime"
)

func main() {
	d, err := os.MkdirTemp("", "hb")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(d)
	out, err := exec.Command("uname", "-m").Output()
	if err != nil {
		panic(err)
	}
	fmt.Printf("GO %s %s/%s temp=%s child=%s", runtime.Version(), runtime.GOOS, runtime.GOARCH, d, out)
}
```

## Failure that changed the plan

The first combined 768 MiB run hit an initramfs write error and ran out of filesystem space. Node lacked a dependency and Python was missing. A 1536 MiB retry worked. Selecting ramfs for this disposable test also worked at 768 MiB. Ramfs can consume unbounded guest memory. Use a small initramfs and separate disk-backed system and workspace images for the app. This test establishes no minimum RAM requirement.

## SHA-256 input record

The installer files and Node download were checked against their publishers' checksum lists. Package hashes were checked against Debian's arm64 Packages index. These are download integrity checks over HTTPS. A release build should additionally verify signed repository metadata.

```text
0c57da85c644612106cba32d3528151c73b752ad72eb0f20b898f677406e5e65  linux
f4a107c98f557563d7129926a2c5314889cc5f1a2561d9a0b4eb916d749e6a1c  initrd.gz
47740c479c839dec174bfffccda8207540211c4d33031759fa168472f2fa6420  node-v26.15.1-linux-arm64.tar.xz
3537fe4fc577a60c8a9568873cd577db7ebc135eb8bb1825f18caf8972d9d2f2  pool/main/b/bzip2/libbz2-1.0_1.0.8-6_arm64.deb
6669b0c52a2e7c6af9adfdabce3ff6e286065cdfbc7b85280862b5f799daebee  pool/main/g/gcc-14/libstdc++6_14.2.0-19_arm64.deb
d84a783b818f2386627604e64b793eb4ac5bb9ea1ba321a194a1c9c82fe09a01  pool/main/libf/libffi/libffi8_3.4.8-2_arm64.deb
924540bd59fdbfa77a0604360efdaca54411a43daf11c7e002a3c64791b67448  pool/main/libz/libzstd/libzstd1_1.5.7+dfsg-1_arm64.deb
8bc2b7607973c432f6f9c9ed21aee21eed0b7041bc0cffb5636dcb2fef3a7334  pool/main/m/mpdecimal/libmpdec4_4.0.1-5_arm64.deb
3655ef258b19142cf6fe38ef89731d5c630b2cf3309632494a720b28c1cfcd85  pool/main/p/python3.13/libpython3.13-minimal_3.13.5-2+deb13u5_arm64.deb
d1178d24e4d143cc6c577d9dc0f26dd982efccc2e600d25ce86361f168a22be0  pool/main/p/python3.13/libpython3.13-stdlib_3.13.5-2+deb13u5_arm64.deb
95237a3ad99bf9366308e16f7c79449c9371c4cff9c883772fb7c254652467eb  pool/main/p/python3.13/python3.13-minimal_3.13.5-2+deb13u5_arm64.deb
5b09efca71cb7a16d67f5453af3989ae1a84fe6b68c6dd3913de527cb0ca23aa  pool/main/s/sqlite3/libsqlite3-0_3.46.1-7+deb13u2_arm64.deb
88f3aa499dc30edf01b9209ab40f11e37edfbecef971f84f4721de1874ed4827  pool/main/x/xz-utils/liblzma5_5.8.1-1+deb13u2_arm64.deb
```
