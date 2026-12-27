. /data/local/tmp/gr-alr/env.sh
if [ -d $R/tmp/debs ]; then alr run --fakeroot sh -c 'dpkg -i --force-depends /tmp/debs/*.deb' 2>&1 | tail -3; rm -r $R/tmp/debs; fi
cp $D/t/alrexec $D/t/vs $R/usr/local/bin/; chmod 755 $R/usr/local/bin/*
alr run git --version; alr run python3 -V; alr run gcc --version | head -1; alr run make -v | head -1
