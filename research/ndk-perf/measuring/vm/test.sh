#!/bin/zsh
# test.sh <name> <tree>: copy a tree into the VM, build it there and run its tests
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
S=${PERF_SCRATCH}
mkdir -p $S/vmshare/$1; rsync -a --delete --exclude .git $2/tawcroot $S/projects/wmww_tawc/deps $S/vmshare/$1/; cp $S/vm/build_linux.sh $S/vmshare/
limactl shell --workdir / tawc-test bash -c "mkdir -p ~/src; rsync -a --delete $S/vmshare/$1/ ~/src/$1/; bash $S/vmshare/build_linux.sh ~/src/$1 ~/b/$1 > ~/b_$1.log 2>&1 || { grep -E 'error|undefined' ~/b_$1.log | head -20; exit 1; }
ulimit -n 65536; cd ~/b/$1; timeout 500 ./tests > ~/$1.log 2>&1; sed 's/\x1b\[[0-9;]*[a-zA-Z]//g; s/\x1b\]8;;[^\x1b]*\x1b\\\\//g' ~/$1.log > ~/$1.txt; tail -1 ~/$1.txt; grep -n -A7 'oh no' ~/$1.txt | cut -c1-170 | head -90"
