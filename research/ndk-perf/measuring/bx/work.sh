#!/system/bin/sh
# work.sh VERSION setup|check|time
D=/data/local/tmp/gr-bionicx; R=$D/r; v=$1
run() { env -i BIONICX_ROOTFS=$R BIONICX_TMPDIR=$D/t BIONICX_DNS_SERVERS=192.168.1.1,8.8.8.8 LD_PRELOAD=$D/rt-$v.so PATH=/usr/bin:/usr/sbin:/bin HOME=$D/t LANG=C.UTF-8 "$@"; }
SH=$R/usr/bin/dash
case $2 in
setup)
  run $SH -c 'cd /tmp && rm -rf repo && mkdir repo && cd repo && git init -q . && git config user.email a@b && git config user.name a && for d in 0 1 2 3 4 5 6 7 8 9; do mkdir d$d; for f in 0 1 2 3 4 5 6 7 8 9; do cp /usr/share/perl5/Debconf/*.pm d$d/ 2>/dev/null; echo $d$f > d$d/f$f; done; done; git add . && git commit -qm x && git status --short | wc -l';;
check)
  run $SH -c 'cd /tmp; cat /etc/resolv.conf; id -u; ls -la /usr/bin | wc -l; find /usr -name "*.so*" | sort | md5sum; dpkg -l | md5sum; readlink -f /usr/bin/sh; python3.13 -c "import os,json,hashlib,socket;print(os.path.realpath(\"/etc/resolv.conf\"),os.stat(\"/tmp\").st_mode,os.listdir(\"/etc\")[:0],os.environ.get(\"BIONICX_ROOTFS\"))"; perl -e "print -e \"/usr/bin/perl\" ? \"yes\n\":\"no\n\""; mktemp -u /tmp/abc.XXXXXX | wc -c; echo hi > /tmp/f; cat /tmp/f; stat -c %s /usr/bin/true /none 2>&1; env | sort; cd repo && git log --oneline | wc -l; git status --short | wc -l; test -e /usrx || echo no; ls /dev/shm; cat /proc/sys/fs/inotify/max_user_watches /etc/shells; ls /binx /varx 2>&1; python3.13 -c "print(open(\"/\"+\"usr/share/\"+\"x\"*4060).read())" 2>&1 | tail -1 | cut -c 1-60' 2>&1;;
contract)
  C=$D/contract-$v
  env -i BIONICX_ROOTFS=$C/root BIONICX_APP=$C/app BIONICX_TMPDIR=$C/tmp BIONICX_CHILD_FLAGS="--disable-crashpad-for-testing --use-angle=vulkan" BIONICX_CHILD_DROP_FLAGS=--disable-gpu-compositing BIONICX_DNS_SERVERS=127.0.0.53,127.0.0.54 SSL_CERT_FILE=/captured-cert SSL_CERT_DIR=/captured-certs NODE_EXTRA_CA_CERTS=/captured-cert SHELL=/bin/sh HOME=/captured-home PATH=/usr/bin:/bin LANG=C.UTF-8 LD_PRELOAD=$C/libbionicx-runtime.so $C/bin/runtime-contract-probe $C/root $C/tmp; echo "$v contract exit $?";;
time)
  B=$R/usr/bin/grbench
  echo "$v paths $(run $B paths)"
  echo "$v start $(run $B starts 300 /usr/bin/true)"
  for i in 1 2; do run $B starts 300 /usr/bin/true > $D/t/p$i & done; wait; echo "$v start2parallel $(cat $D/t/p1 $D/t/p2 | sort -n | tail -1)"
  echo "$v sh100 $(run $B starts 5 $SH -c 'i=0; while [ $i -lt 100 ]; do /usr/bin/basename /a/b/$i; i=$((i+1)); done >/dev/null')"
  echo "$v find $(run $B starts 7 /usr/bin/find /usr -type f -size +100k -name nothing)"
  echo "$v dpkg $(run $B starts 15 $SH -c 'dpkg -l >/dev/null')"
  echo "$v python $(run $B starts 15 /usr/bin/python3.13 -c 'import json, socket, subprocess')"
  echo "$v git $(run $B starts 15 $SH -c 'cd /tmp/repo; git status --short')"
;;
esac
