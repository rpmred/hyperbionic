set -eu
cd "$HB_BUILD"
cp "$OLDPWD"/package*.json .
node --version
npm --version
npm ci --no-fund --no-audit --ignore-scripts --fetch-retries=1 --loglevel=http
./node_modules/.bin/codex --version
