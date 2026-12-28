#!/bin/sh
# Run in the same project as edit.py. Separate compiler diagnostics from timing.
set -eu
dir=$(mktemp -d "$HB_BUILD/phases.XXXXXX")
trap 'rm -rf "$dir"' EXIT
cp package.json package-lock.json tsconfig.json version.ts typescript-5.9.3.tgz "$dir"
cd "$dir"
npm ci --offline --no-fund --no-audit --ignore-scripts --silent
tsc=node_modules/typescript/bin/tsc
node "$tsc" --pretty false
for i in 1 2 3; do
    printf 'unchanged %s\n' "$i"
    node "$tsc" --pretty false --extendedDiagnostics
    printf '\n// change %s\n' "$i" >> version.ts
    printf 'comment %s\n' "$i"
    node "$tsc" --pretty false --extendedDiagnostics
    grep -q "// change $i" dist/version.js
done
