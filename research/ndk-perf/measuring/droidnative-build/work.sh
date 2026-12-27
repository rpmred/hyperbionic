# The workloads, run inside the guest: work.sh <name>
export HOME=/root; cd /root
case $1 in
  find) find /usr -name '*.py' | wc -l;;
  du) du -s /usr/share | wc -l;;
  tar) tar -cf - -C /usr/lib/python3* . | md5sum;;
  untar) rm -rf /tmp/x; mkdir /tmp/x; tar -xf /root/src.tar -C /tmp/x; find /tmp/x | wc -l;;
  git) git -C /root/repo status --short | wc -l;;
  python) for i in 1 2 3; do python3 -c 'import json, subprocess, http.client; print(len(json.dumps([1])))'; done;;
  shloop) i=0; while [ $i -lt 40 ]; do /usr/bin/true; i=$((i+1)); done; echo $i;;
  compile) python3 -m compileall -q -f /root/repo/json /root/repo/email && echo done;;
  parfind) for i in 1 2 3 4; do find /usr/share -name '*.py' | wc -l & done; wait;;
  parsh) for j in 1 2 3 4; do (i=0; while [ $i -lt 15 ]; do /usr/bin/true; i=$((i+1)); done) & done; wait; echo ok;;
  compute) python3 -c 's = 0
for i in range(6000000): s += i % 7
print(s)';;
  parcompute) for j in 1 2 3 4; do python3 -c 's = 0
for i in range(6000000): s += i % 7
print(s)' & done; wait;;
  gzip) gzip -c /root/src.tar | gzip -dc | md5sum;;
  nproc) for i in 1 2 3 4 5 6 7 8 9 10; do find /usr/share/zoneinfo | wc -l; nproc; python3 -c 'import os; print(len(os.sched_getaffinity(0)))'; done;;
esac
