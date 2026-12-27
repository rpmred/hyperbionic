D=/data/local/tmp/gr-tawc; R=$D/root; cd $R/root
export HOME=/root LC_ALL=C PYTHONDONTWRITEBYTECODE=1 PATH=/usr/bin:/bin
for i in 1 2 3; do for e in tawcroot tawcroot_after tawcroot_after2; do
  g() { $D/$e -r $R -b /dev:/dev -b /proc:/proc -- "$@" 2>&1; echo "exit $?"; }
  [ $i = 1 ] && { echo "$e ls $(g /usr/bin/ls -lR /usr/lib/python3.13 | md5sum)"
  echo "$e git $(g /usr/bin/git -C /root/repo status --short | md5sum)"
  echo "$e tar $(g /usr/bin/tar -cf - -C /usr/lib/python3.13 . | md5sum)"; }
  echo "$e py $(g /usr/bin/python3.13 -c 'import os,json,sys; print(sorted(os.listdir("/usr/lib")), os.path.realpath("/lib"), sys.argv, open("/proc/self/cmdline").read())' | md5sum)"
  echo "$e find $(g /usr/bin/find /usr -newer /etc/passwd | sort | md5sum)"
  echo "$e cmd $(g /usr/bin/bash -c 'cat </proc/self/cmdline; cat /proc/self/cmdline; bash -c "cat /proc/\$\$/cmdline /proc/\$\$/comm; tr \"\\0\" \" \" </proc/\$\$/cmdline"; cd /usr/lib/../bin; pwd -P; readlink -f /lib; cat /proc/self/cmdline '"$(printf 'long%.0s ' $(seq 400))"' 2>/dev/null; bash -c "exit 3"; echo $?' x yy zzz | tee $D/cmd_$e.txt | md5sum) $(wc -c < $D/cmd_$e.txt)"
done; done
