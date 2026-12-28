'use strict'
const http = require('node:http')
const { createCipheriv, createDecipheriv, randomBytes } = require('node:crypto')
const assert = require('node:assert/strict')
const { hrtime } = require('node:process')

const limit = 1024 * 1024
const now = hrtime.bigint
let requests = 0, bytes = 0, encryptNs = 0, verified = 0

function encrypt(body, verify) {
  const start = now()
  const secret = randomBytes(32).toString('hex')
  const key = Buffer.from(secret, 'hex')
  const iv = randomBytes(12)
  const cipher = createCipheriv('aes-256-gcm', key, iv)
  const payload = Buffer.concat([cipher.update(body), cipher.final()])
  const tag = cipher.getAuthTag()
  const result = Buffer.concat([iv, payload, tag])
  encryptNs += Number(now() - start)
  if (verify) {
    const check = createDecipheriv('aes-256-gcm', key, result.subarray(0, 12))
    check.setAuthTag(result.subarray(-16))
    assert.deepEqual(Buffer.concat([check.update(result.subarray(12, -16)), check.final()]), body)
    verified++
  }
  key.fill(0)
  return result
}

const server = http.createServer(async (req, res) => {
  if (req.method !== 'POST' || req.url !== '/ping') return res.writeHead(404).end()
  const size = Number(req.headers['content-length'])
  if (!Number.isSafeInteger(size) || size < 0 || size > limit) return res.writeHead(413).end()
  try {
    const chunks = []
    for await (const chunk of req) chunks.push(chunk)
    const body = Buffer.concat(chunks)
    assert.equal(body.length, size)
    const result = encrypt(body, requests < 3)
    requests++
    bytes += size
    res.writeHead(200, { 'Content-Type': 'application/octet-stream', 'Content-Length': result.length })
    res.end(result)
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
    res.writeHead(500).end()
  }
})
server.listen(Number(process.argv[2] || 0), '127.0.0.1', () => {
  console.log(JSON.stringify({ port: server.address().port, pid: process.pid, node: process.version }))
})
process.once('SIGTERM', () => server.close(() => {
  const { maxRSS, minorPageFault, majorPageFault, userCPUTime, systemCPUTime } = process.resourceUsage()
  console.log(JSON.stringify({ requests, bytes, verified, encryptNs, maxRSS, minorPageFault, majorPageFault, userCPUTime, systemCPUTime }))
}))
