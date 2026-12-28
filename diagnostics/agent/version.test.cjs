const assert = require('node:assert/strict')
const test = require('node:test')
const {isStable} = require('./dist/version.js')
const semver = require('./cli/node_modules/semver')

test('stable releases include build metadata and exclude prereleases', () => {
  for (const version of ['1.2.3', '0.1.0+build-1', '1.2.3-alpha.1']) {
    assert.equal(isStable(version), semver.prerelease(version) === null, version)
  }
})
