const assert = require('node:assert/strict')
const fs = require('node:fs')
const {execFileSync} = require('node:child_process')
async function run() {
  assert.equal(process.version, 'v26.15.1')
  assert.equal(require('../addon.node') + require('hb-local'), 42)
  assert.equal(execFileSync(process.execPath, ['-p', '6*7'], {encoding:'utf8'}).trim(), '42')
  const link = '/work/link-' + process.pid
  fs.linkSync('/work/addon.node', link)
  try {
    assert.equal(fs.statSync(link).ino, fs.statSync('/work/addon.node').ino)
  } finally { fs.unlinkSync(link) }
  const {address} = await require('node:dns').promises.lookup('localhost', {family:4})
  assert.equal(address, '127.0.0.1')
  console.log('node=26.15.1 addon+package=42 child=42 link=ok localhost=ok')
}
run().catch(error => { console.error(error); process.exitCode = 1 })
