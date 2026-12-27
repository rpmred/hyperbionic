# t3.sh <name>: the suite as built; again with every static program run from a patched copy; the in-process tests with the path cache on
mkdir -p ~/src; rsync -a --delete $S/vmshare/$1/ ~/src/$1/
ulimit -n 65536
clean() { sed 's/\x1b\[[0-9;]*[a-zA-Z]//g; s/\x1b\]8;;[^\x1b]*\x1b\\\\//g'; }
for k in "" -DTAWCROOT_SHIM_EAGER=1; do n=$1${k:+e}
 EXTRA="$k" bash $S/vmshare/build_linux.sh ~/src/$1 ~/b/$n > ~/b_$n.log 2>&1 || { grep -E 'error|undefined' ~/b_$n.log | head -20; exit 1; }
 cd ~/b/$n; timeout 500 ./tests 2>&1 | clean > ~/$n.txt; done
cd ~/b/$1; TAWCROOT_TEST_PATHCACHE=1 timeout 300 ./tests '(hosted_|fs_|path_|translate_|linkstore_|link_|dac_|rescue_|ro_|shm_|fast_).*' 2>&1 | clean > ~/$1.pc.txt
for f in ~/$1.txt ~/$1e.txt ~/$1.pc.txt; do echo "== $f"; grep -E 'tests passed|of .* (answered|trap)' $f; grep -n -A9 'oh no' $f | cut -c1-150 | head -60; done
