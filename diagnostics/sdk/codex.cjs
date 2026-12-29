'use strict'
// Offline tool execution test. A scripted Responses endpoint supplies a fixed edit, no model.
const { spawn, spawnSync } = require('node:child_process')
const fs = require('node:fs')
const http = require('node:http')
const assert = require('node:assert/strict')
const path = require('node:path')
const { once } = require('node:events')

async function main () {
  const bin = path.resolve('node_modules/.bin/codex')
  const cwd = fs.mkdtempSync(process.env.HB_BUILD + '/cli-')
  const home = fs.mkdtempSync(process.env.HB_BUILD + '/config-')
  const test = "require('node:assert/strict').equal(require('./value.cjs'),42)\n"
  fs.writeFileSync(cwd + '/check.cjs', test)
  fs.writeFileSync(cwd + '/value.cjs', 'module.exports=0\n')
  const check = () => spawnSync('node', ['check.cjs'], { cwd }).status
  assert.equal(check(), 1)
  let calls = 0
  let observed = false
  const server = http.createServer(async (req, res) => {
    if (req.method !== 'POST' || req.url !== '/v1/responses') return res.writeHead(404).end()
    const chunks = []
    for await (const chunk of req) chunks.push(chunk)
    const request = JSON.parse(Buffer.concat(chunks).toString())
    const step = ++calls
    assert.ok(step <= 2)
    if (step === 2) {
      observed = request.input.some(item => item.type === 'function_call_output' &&
        item.call_id === 'edit' && JSON.stringify(item.output).includes('checked-42'))
    }
    const cmd = "printf 'module.exports=42\\n' > value.cjs && node check.cjs && echo checked-42"
    const name = request.tools.some(t => t.name === 'exec_command') ? 'exec_command' : 'shell_command'
    const item = step === 1
      ? { type: 'function_call', id: 'fc_1', call_id: 'edit', name,
          arguments: JSON.stringify(name === 'exec_command' ? { cmd } : { command: cmd }) }
      : { type: 'message', id: 'msg_2', role: 'assistant', status: 'completed',
          content: [{ type: 'output_text', text: 'Finished fixture edit.', annotations: [] }] }
    const id = 'resp_' + step
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    for (const event of [
      { type: 'response.created', response: { id, status: 'in_progress' } },
      { type: 'response.output_item.done', output_index: 0, item },
      { type: 'response.completed', response: { id, status: 'completed', output: [item] } }
    ]) res.write('event: ' + event.type + '\ndata: ' + JSON.stringify(event) + '\n\n')
    res.end()
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  try {
    const url = 'http://127.0.0.1:' + server.address().port + '/v1'
    const proc = spawn(bin, ['exec', '--skip-git-repo-check', '--no-subagents', '--ephemeral', '--json',
      '--sandbox', 'danger-full-access', '--web-search', 'disabled', '-m', 'local-fixture',
      '-c', 'model_provider="fixture"',
      '-c', 'model_providers.fixture={name="Fixture",base_url="' + url + '",wire_api="responses"}',
      'Fix value.cjs and run node check.cjs.'], {
      cwd, env: { ...process.env, CODEX_HOME: home }, stdio: ['ignore', 'inherit', 'inherit'], timeout: 60000
    })
    const [exit] = await once(proc, 'exit')
    assert.equal(exit, 0)
    assert.equal(calls, 2)
    assert.ok(observed)
    assert.equal(fs.readFileSync(cwd + '/check.cjs', 'utf8'), test)
    assert.equal(check(), 0)
    console.log('verified scripted CLI edit')
  } finally {
    server.close()
  }
}
main().catch(e => { console.error(e); process.exitCode = 1 })
