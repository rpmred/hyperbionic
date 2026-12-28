'use strict'
const { spawn } = require('node:child_process')
const http = require('node:http')
const { randomBytes } = require('node:crypto')
const { once } = require('node:events')
const { createInterface } = require('node:readline')
const assert = require('node:assert/strict')
const { performance } = require('node:perf_hooks')
const { join } = require('node:path')

const agent = new http.Agent({ keepAlive: true, maxSockets: 8 })
let requests = 0, bytes = 0
const seen = new Set()

function ping(port, body, expected = 200) {
  return new Promise((resolve, reject) => {
    const req = http.request({
      host: '127.0.0.1', port, agent, method: 'POST', path: '/ping',
      headers: { 'Content-Length': body.length }
    }, async res => {
      try {
        assert.equal(res.statusCode, expected)
        const parts = []
        for await (const chunk of res) parts.push(chunk)
        if (expected !== 200) return resolve()
        const frame = Buffer.concat(parts)
        assert.equal(res.headers['content-type'], 'application/octet-stream')
        assert.equal(frame.length, body.length + 28)
        const iv = frame.toString('hex', 0, 12)
        assert(!seen.has(iv))
        seen.add(iv)
        if (body.length) assert(!frame.subarray(12, -16).equals(body))
        requests++
        bytes += body.length
        resolve(frame)
      } catch (err) { reject(err) }
    })
    req.setTimeout(10000, () => req.destroy(new Error('request timeout')))
    req.on('error', reject)
    req.end(body)
  })
}

async function check(port) {
  const body = Buffer.from('ping')
  const first = await ping(port, body)
  const next = await ping(port, body)
  assert(!first.subarray(12, -16).equals(next.subarray(12, -16)))
  await ping(port, Buffer.alloc(0))
  await ping(port, Buffer.alloc(1048577), 413)
}

async function measure(port, size, parallel, count) {
  const data = randomBytes(size)
  const times = []
  for (let i = 0; i < 16; i++) await ping(port, data)
  const start = performance.now()
  await Promise.all(Array.from({ length: parallel }, async () => {
    for (let i = 0; i < count / parallel; i++) {
      const t = performance.now()
      await ping(port, data)
      times.push(performance.now() - t)
    }
  }))
  const ms = performance.now() - start
  assert.equal(times.length, count)
  times.sort((a, b) => a - b)
  const pct = p => times[Math.ceil(count * p) - 1]
  console.log(JSON.stringify({ size, parallel, count, ms, rps: count * 1000 / ms,
    p50: pct(.5), p95: pct(.95), p99: pct(.99) }))
}

async function run() {
  if (process.argv[2]) {
    await check(Number(process.argv[2]))
    console.log(JSON.stringify({ external: true, requests, bytes, oversizedRejected: true }))
    return
  }
  const start = performance.now()
  const server = spawn(process.execPath, [join(__dirname, 'server.cjs')], { stdio: ['ignore', 'pipe', 'inherit'] })
  const exit = once(server, 'exit')
  const lines = createInterface({ input: server.stdout })[Symbol.asyncIterator]()
  try {
    const ready = JSON.parse((await lines.next()).value)
    const listenMs = performance.now() - start
    assert.equal(ready.pid, server.pid)
    await check(ready.port)
    console.log(JSON.stringify({ ...ready, listenMs, validationMs: performance.now() - start - listenMs }))
    for (const parallel of [1, 8]) {
      for (const [size, count] of [[1024, 4096], [65536, 2048], [1048576, 256]]) {
        await measure(ready.port, size, parallel, count)
      }
    }
  } finally {
    agent.destroy()
    server.kill('SIGTERM')
  }
  const stats = JSON.parse((await lines.next()).value)
  assert.deepEqual(await exit, [0, null])
  assert.equal(stats.requests, requests)
  assert.equal(stats.bytes, bytes)
  assert.equal(stats.verified, 3)
  console.log(JSON.stringify(stats))
}

run().catch(err => { console.error(err); process.exitCode = 1 }).finally(() => agent.destroy())
