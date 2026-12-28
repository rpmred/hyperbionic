'use strict'
const http = require('node:http')
const { createCipheriv, createDecipheriv, randomBytes } = require('node:crypto')
const assert = require('node:assert/strict')
const { fork } = require('node:child_process')
const { once } = require('node:events')
const { performance } = require('node:perf_hooks')

function server() {
  let served = 0, bytes = 0, verified = 0, encryptMS = 0
  const listener = http.createServer(async (req, res) => {
    assert.equal(req.method, 'POST')
    assert.equal(req.url, '/ping')
    const chunks = []
    for await (const chunk of req) chunks.push(chunk)
    const body = Buffer.concat(chunks)
    const begin = performance.now()
    const secret = randomBytes(32).toString('hex')
    const key = Buffer.from(secret, 'hex')
    const iv = randomBytes(12)
    const cipher = createCipheriv('aes-256-gcm', key, iv)
    const frame = Buffer.concat([iv, cipher.update(body), cipher.final(), cipher.getAuthTag()])
    encryptMS += performance.now() - begin
    if (served < 3 || served % 100 === 0) {
      const decipher = createDecipheriv('aes-256-gcm', key, iv)
      decipher.setAuthTag(frame.subarray(-16))
      assert.deepEqual(Buffer.concat([decipher.update(frame.subarray(12, -16)), decipher.final()]), body)
      verified++
    }
    key.fill(0)
    bytes += body.length
    served++
    res.end(frame)
  })
  listener.listen(0, '127.0.0.1', () => process.send(listener.address().port))
  process.once('message', () => listener.close(() => {
    const { user, system } = process.cpuUsage()
    process.send({ served, bytes, verified, encryptMS, serverUser: user / 1000, serverSys: system / 1000 })
    process.disconnect()
  }))
}

async function client(size, profile) {
  const agent = new http.Agent({ keepAlive: true, maxSockets: 8 })
  const body = randomBytes(size)
  const child = fork(__filename, ['server'], { execArgv: profile ?
    ['--cpu-prof', '--cpu-prof-interval=1000', '--cpu-prof-name=http.cpuprofile'] : [] })
  const exit = once(child, 'exit')
  const seen = new Set()
  try {
    const [port] = await once(child, 'message')
    async function ping() {
      const req = http.request({ host:'127.0.0.1', port, agent, method:'POST', path:'/ping' })
      const response = once(req, 'response')
      req.setTimeout(15000, () => req.destroy(new Error('HTTP timeout')))
      req.end(body)
      const [res] = await response
      assert.equal(res.statusCode, 200)
      const parts = []
      for await (const chunk of res) parts.push(chunk)
      const data = Buffer.concat(parts)
      assert.equal(data.length, size + 28)
      assert(!body.equals(data.subarray(12, -16)))
      const iv = data.toString('hex', 0, 12)
      assert(!seen.has(iv))
      seen.add(iv)
    }
    const count = process.argv[3] === 'trace' ? 64 : size === 1024 ? 4096 : 1024
    for (let i=0;i<32;i++) await ping()
    const begin = performance.now()
    await Promise.all(Array.from({length:8}, async () => {
      for (let i=0;i<count/8;i++) await ping()
    }))
    const ms = performance.now() - begin
    agent.destroy()
    const reply = once(child, 'message')
    child.send('done')
    const [stats] = await reply
    assert.deepEqual(await exit, [0, null])
    assert.equal(stats.served, count + 32)
    assert.equal(stats.bytes, stats.served * size)
    assert.equal(stats.verified, 3 + Math.floor((stats.served-1)/100))
    console.log(JSON.stringify({size, count, ms, ...stats}))
  } finally {
    agent.destroy()
    if (child.exitCode === null) child.kill()
  }
}

if (process.argv[2] === 'server') server()
else client(Number(process.argv[2]), process.argv[3] === 'profile').catch(e => {
  console.error(e)
  process.exitCode = 1
})
