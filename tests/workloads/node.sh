set -eu
cd /work
gcc -shared -fPIC -I/opt/node/include/node tests/addon.c -o addon.node
/opt/node/bin/node /opt/node/lib/node_modules/npm/bin/npm-cli.js install ./tests/package --offline --no-fund --no-audit --ignore-scripts --silent
exec /opt/node/bin/node tests/check.js
