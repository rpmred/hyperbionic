#!/bin/sh
set -eu
cd "$HB_BUILD"
mkdir release-fixture
cd release-fixture
printf '%s' "$1" | base64 -d | gzip -d > package-lock.json
node -e 'const p=require("./package-lock.json").packages[""];require("fs").writeFileSync("package.json",JSON.stringify(p))'
npm ci --no-fund --no-audit --ignore-scripts --fetch-retries=1 --maxsockets=4
./node_modules/.bin/eslint -v
echo 'module preview.test/demo' >go.mod
echo 'package demo; import "testing"; func TestVersion(t *testing.T){if version()!=42{t.Fatal("stale")}}' > main_test.go
echo 'package demo; func version()int{return 42}' > main.go
go test .
go test . | grep -F '(cached)'
printf retained > one
ln one two
ln -s two link
