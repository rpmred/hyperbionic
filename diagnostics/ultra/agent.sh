#!/bin/sh
# Trusted fixture inside a separate developer UID with a local model only.
set -eu
export PATH="$HB_BUILD/node_modules/.bin:$PATH"
dir=$(mktemp -d "$HB_BUILD/edit.XXXXXX")
cd "$dir"
export CODEX_HOME="$dir/.codex"
mkdir "$CODEX_HOME"
codex --version
cat > stable.cjs <<'JS'
module.exports = version => version.length > 0
JS
cat > check.cjs <<'JS'
const assert = require('node:assert/strict')
const stable = require('./stable.cjs')
assert.equal(stable('1.0.0-rc.3'), false)
assert.equal(stable('0.4.0+build-1'), true)
JS
before=$(sha256sum stable.cjs)
testhash=$(sha256sum check.cjs)
if node check.cjs 2>initial; then exit 1; fi
grep -q ERR_ASSERTION initial
rm initial
echo start
codex exec --skip-git-repo-check --no-subagents --ephemeral --json \
    --sandbox danger-full-access --web-search disabled \
    -m qwen3.8:27b -c 'model_provider="localtest"' \
    -c 'model_providers.localtest={name="Local",base_url="http://127.0.0.1:21547/v1",wire_api="responses"}' \
    'Work only inside this directory, without network or git. First run node check.cjs and inspect the source and tests. Fix only stable.cjs. For valid semver strings return false for prereleases, true for stable versions, and false for the empty string. Run node check.cjs to verify. Use shell commands. Reply with one sentence.'
test "$(sha256sum stable.cjs)" != "$before"
test "$(sha256sum check.cjs)" = "$testhash"
node check.cjs
node - <<'JS'
const assert = require('node:assert/strict')
const stable = require('./stable.cjs')
for (const version of ['', '5.1.4-alpha+build', '1.0.0-preview.0']) assert.equal(stable(version), false)
for (const version of ['10.0.1', '2.1.1+build-beta']) assert.equal(stable(version), true)
JS
sha256sum stable.cjs
echo validated
