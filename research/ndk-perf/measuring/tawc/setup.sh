cd /data/local/tmp/gr-tawc
R=$PWD/root; T="./tawcroot -r $R -b /dev:/dev -b /proc:/proc --"
mkdir -p $R/root/repo; echo > $R/dev/null 2>/dev/null
$T /usr/bin/env -i HOME=/root PATH=/usr/bin bash -c 'cd /root/repo && git init -q . 2>&1 && git config user.email t@example.com && git config user.name t && for d in $(seq 1 40); do mkdir -p src/m$d/deep/er; for f in $(seq 1 50); do echo $f > src/m$d/deep/er/f$f.txt; done; done; git add -A && git commit -qm x && git status --short | wc -l; ls -R | wc -l'
