set -eu
cd "$HB_BUILD"
mkdir -p exercise
export PATH="$HB_BUILD/node_modules/.bin:$PATH"
export CODEX_HOME="$HOME/.codex"
mkdir -p "$CODEX_HOME"
cd exercise
printf '%s\n' 'module.exports = xs => xs' > unique.cjs
cat > check.cjs <<'JS'
const assert = require('node:assert/strict')
const unique = require('./unique.cjs')
assert.deepEqual(unique([3,1,3,2,1]), [3,1,2])
assert.deepEqual(unique(['a','a','A']), ['a','A'])
JS
if node check.cjs >/dev/null 2>&1; then exit 1; fi
echo 'initial tests failed as expected'
codex exec --skip-git-repo-check --no-subagents --ephemeral --json \
    --sandbox "${1:-workspace-write}" --web-search disabled \
    -m qwen3.8:27b -c 'model_provider="localtest"' \
    -c 'model_providers.localtest={name="Local",base_url="http://127.0.0.1:21547/v1",wire_api="responses"}' \
    'Fix unique.cjs in this directory. Export a function returning a new array without duplicates in first occurrence order. Change only unique.cjs. Run node check.cjs to verify. Use shell commands. Reply with one sentence.'
cat unique.cjs
node check.cjs
node - <<'JS'
const assert = require('node:assert/strict')
const unique = require('./unique.cjs')
const sample = Object.freeze([0,5,0,9,5,1,0])
assert.deepEqual(unique(sample), [0,5,9,1])
assert.deepEqual(unique([]), [])
assert.notEqual(unique(sample),sample)
console.log('external tests passed')
JS
