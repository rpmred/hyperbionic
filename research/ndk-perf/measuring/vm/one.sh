#!/bin/zsh
# one.sh <name> <tree> <test regex>: rebuild in the VM and run some tests
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
S=${PERF_SCRATCH}
mkdir -p $S/vmshare/$1; rsync -a --delete --exclude .git $2/tawcroot $S/projects/wmww_tawc/deps $S/vmshare/$1/
limactl shell --workdir / tawc-test bash -c "rsync -a --delete $S/vmshare/$1/ ~/src/$1/; bash $S/vmshare/build_linux.sh ~/src/$1 ~/b/$1 > ~/b_$1.log 2>&1 || { grep -E 'error|undefined' ~/b_$1.log | head; exit 1; }; ulimit -n 65536; cd ~/b/$1; timeout 300 ./tests '$3' 2>&1 | sed 's/\x1b\[[0-9;]*[a-zA-Z]//g; s/\x1b\]8;;[^\x1b]*\x1b\\\\//g' | tail -40"
