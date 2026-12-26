set -eu
cd /work
gcc -shared -fPIC -I/opt/python/include/python3.15 tests/pymodule.c -o hbext.so
/opt/python/bin/python3 -I tests/wheel.py
exec /opt/python/bin/python3 -I -c 'import hbext; assert "site-packages" in hbext.__file__; print("wheel=%d"%hbext.answer())'
