#!/bin/zsh
# test3.sh <name> <tree>: t3.sh in the VM
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
S=${PERF_SCRATCH}
mkdir -p $S/vmshare/$1; rsync -a --delete --exclude .git $2/tawcroot $S/projects/wmww_tawc/deps $S/vmshare/$1/; cp $S/vm/build_linux.sh $S/vmshare/
limactl shell --workdir / tawc-test env S=$S bash $S/vmshare/t3.sh $1
