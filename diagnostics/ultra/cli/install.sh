#!/bin/sh
# Supply the two committed manifests as literal arguments.
set -eu
dir=$(mktemp -d /work/cli.XXXXXX)
cd "$dir"
printf '%s\n' "$1" > package.json
printf '%s\n' "$2" > package-lock.json
sha=$(sha256sum package-lock.json)
curl -fSs --max-time 30 https://registry.npmjs.org/typescript/5.9.3 -o metadata.json
node -e 'require("node:assert/strict").equal(require("./metadata.json").version,"5.9.3")'
npm ci --cache .npm --no-fund --no-audit --ignore-scripts --fetch-retries=0
test "$(sha256sum package-lock.json)" = "$sha"
./node_modules/.bin/codex --version
echo "$dir"
