D=/data/local/tmp/gr-tawc; R=$D/root
for e in tawcroot tawcroot_after tawcroot_after2; do for a in 1 2; do
  echo "== $e"; $D/$e -r $R -b /dev:/dev -b /proc:/proc -- /usr/bin/bash -c 'cat </proc/self/cmdline; echo; cat /proc/self/cmdline; echo; bash -c "cat /proc/\$\$/cmdline; cat /proc/\$\$/comm"' x yy zzz | od -A d -c | head -40
done; done
