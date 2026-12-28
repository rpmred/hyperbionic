#!/bin/sh
set -eu
cd "$HB_BUILD/release-fixture"
test "$(cat link)" = retained
test one -ef two
test "$(stat -c %h two)" = 2
test "$(readlink link)" = two
echo 'link identity retained'
sha=$(sha256sum package-lock.json)
npm ci --offline --no-fund --no-audit --ignore-scripts
test "$sha" = "$(sha256sum package-lock.json)"
./node_modules/.bin/eslint -v
go test . | grep -F '(cached)'
echo 'package demo; func version()int{return 41}' > main.go
if go test . >red.log 2>&1; then exit 1; fi
grep -F stale red.log
echo 'package demo; func version()int{return 42}' > main.go
go test .
echo 'upgrade verified'
