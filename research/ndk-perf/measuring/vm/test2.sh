#!/bin/zsh
# test2.sh <name> <tree>: build in the VM; run the suite, then the in-process tests with the shared path cache on
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
S=${PERF_SCRATCH}
mkdir -p $S/vmshare/$1; rsync -a --delete --exclude .git $2/tawcroot $S/projects/wmww_tawc/deps $S/vmshare/$1/; cp $S/vm/build_linux.sh $S/vmshare/
cat > $S/vmshare/t2.sh <<'I'
mkdir -p ~/src; rsync -a --delete $S/vmshare/$1/ ~/src/$1/; bash $S/vmshare/build_linux.sh ~/src/$1 ~/b/$1 > ~/b_$1.log 2>&1 || { grep -E 'error|undefined' ~/b_$1.log | head -20; exit 1; }
ulimit -n 65536; cd ~/b/$1
clean() { sed 's/\x1b\[[0-9;]*[a-zA-Z]//g; s/\x1b\]8;;[^\x1b]*\x1b\\\\//g'; }
timeout 500 ./tests 2>&1 | clean > ~/$1.txt
TAWCROOT_TEST_PATHCACHE=1 timeout 300 ./tests '(hosted_|fs_|path_|translate_|linkstore_|link_|dac_|rescue_|ro_|shm_).*' 2>&1 | clean > ~/$1.pc.txt
for f in ~/$1.txt ~/$1.pc.txt; do echo "== $f"; grep -E 'tests passed|of .* (answered|took)' $f; grep -n -A9 'oh no' $f | cut -c1-150 | head -80; done
I
limactl shell --workdir / tawc-test env S=$S bash $S/vmshare/t2.sh $1
