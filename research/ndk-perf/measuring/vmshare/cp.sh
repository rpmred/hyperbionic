cd ~/b/hb; F=$(find . -name 'static_open_creat_argv1*' -type f | head -1); echo "$F"; rm -rf /tmp/fr; mkdir -p /tmp/fr/r/bin; cp $F /tmp/fr/r/bin/x
readelf -lW $F | sed -n 1,30p; readelf -SW $F | grep -E 'text|symtab|shstr'; objdump -d $F | grep -B8 svc | head -60
for i in 1 2 3; do ./tawcroot -r /tmp/fr/r -- /bin/x /made; echo "rc $?"; ls -la /tmp/fr/*.shim | tail -n +4 | cut -c1-200; done; uname -r; ls -la /tmp/fr
