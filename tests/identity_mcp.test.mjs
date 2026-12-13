// tax_add_identity through a real MCP client, with the network blocked except the loopback page
// (tests/no_network_guard.mjs) and child processes forbidden. Two paths:
//  1. the app supports URL elicitation: the link goes to the app, never into a tool answer;
//  2. it doesn't: the browser can't be opened here, so the tool returns the link.
// Either way, no tool answer may hold a name, SSN or bank number.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import { ElicitRequestSchema, ElicitationCompleteNotificationSchema } from '@modelcontextprotocol/sdk/types.js'
import { submitPage, SECRETS } from './identity_helper.mjs'
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..')
const server = path.resolve(process.argv[2] || path.join(ROOT, 'mcp', 'server.mjs'))
const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'idmcp-')))
let fail = 0, n = 0
const ok = (c, m) => { n++; if (!c) { fail++; console.log('FAIL', m) } }
const S = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', 'scenarios_2025.json'), 'utf8'))
const input = structuredClone(S.find(s => s.name.startsWith('2025 child care')).input)
input.w2s[0].box2 = 9000
const answersSeen = []
const leaks = () => SECRETS.filter(s => answersSeen.some(t => t.includes(s)))

async function connect(caps) {
  let stderr = ''
  const transport = new StdioClientTransport({ command: process.execPath, stderr: 'pipe', env: { ...process.env, TAX_GUARD_LOCAL_BROWSER: '1' },
    args: ['--permission', '--allow-fs-read=*', `--allow-fs-write=${tmp}`, '--import', path.join(ROOT, 'tests', 'no_network_guard.mjs'), server] })
  transport.stderr?.on('data', d => { stderr += d })
  const c = new Client({ name: 'idtest', version: '1' }, { capabilities: caps })
  await c.connect(transport)
  const call = async (name, args) => { const r = await c.callTool({ name, arguments: args }, undefined, { timeout: 120000 }); const t = r.content[0].text; answersSeen.push(t); let j = null; try { j = JSON.parse(t) } catch {} return { r, t, j } }
  return { c, call, stderr: () => stderr }
}

// path 2: no elicitation
{
  const { c, call, stderr } = await connect({})
  const drafts = path.join(tmp, 'drafts'), final = path.join(tmp, 'final')
  ok(!(await call('tax_fill_forms', { ...input, taxYear: 2025, outDir: drafts })).r.isError, 'drafts filled')
  const a = await call('tax_add_identity', { folder: drafts, finalDir: final })
  ok(!a.r.isError && a.j?.link?.startsWith('http://127.0.0.1:') && a.j.opened_in_browser === false, 'no elicitation, no browser: the link comes back ' + a.t.slice(0, 200))
  ok((await call('tax_add_identity_status', {})).j?.state === 'waiting', 'status: waiting')
  const s = await submitPage(a.j.link)
  ok(s.status === 200, 'filer submits the page')
  const st = await call('tax_add_identity_status', {})
  ok(st.j?.state === 'done' && st.j.identity_added?.['f1040_2025.pdf']?.includes('your SSN'), 'status: done, with labels')
  const v = await call('tax_verify_filled_forms', { folder: final })
  ok(/finished forms match/.test(v.j?.verdict), 'finished folder verifies')
  const again = await call('tax_add_identity', { folder: drafts, finalDir: final })
  ok(again.r.isError && /not empty/.test(again.t), 'a used final folder is refused')
  ok(!/NETWORK ATTEMPT/.test(stderr()), 'no network attempt: ' + stderr().slice(0, 300))
  await c.close()
}
// path 1: URL elicitation
{
  const { c, call, stderr } = await connect({ elicitation: { url: {} } })
  let shown = null, completed = null
  c.setRequestHandler(ElicitRequestSchema, async req => { shown = req.params; setTimeout(() => submitPage(req.params.url), 50); return { action: 'accept' } })
  c.setNotificationHandler(ElicitationCompleteNotificationSchema, nt => { completed = nt.params.elicitationId })
  const drafts = path.join(tmp, 'drafts2'), final = path.join(tmp, 'final2')
  await call('tax_fill_forms', { ...input, taxYear: 2025, outDir: drafts })
  const a = await call('tax_add_identity', { folder: drafts, finalDir: final })
  ok(shown?.mode === 'url' && shown.url.startsWith('http://127.0.0.1:'), 'the app was handed the link')
  ok(a.j?.state === 'done' && !a.t.includes(shown?.url) && !/127\.0\.0\.1/.test(a.t), 'tool answer says done and never shows the link')
  await new Promise(r => setTimeout(r, 100))
  ok(completed === shown?.elicitationId, 'the app was told the page is finished')
  // filer declines
  c.setRequestHandler(ElicitRequestSchema, async () => ({ action: 'decline' }))
  const d = await call('tax_add_identity', { folder: drafts, finalDir: path.join(tmp, 'final3') })
  ok(d.j?.state === 'declined' && (await call('tax_add_identity_status', {})).j?.state === 'closed', 'declined: page closed, nothing written')
  ok(!/NETWORK ATTEMPT/.test(stderr()), 'no network attempt: ' + stderr().slice(0, 300))
  await c.close()
}
// the guard itself: listening beyond loopback, or looking up a real name, ends the process
import { spawnSync } from 'node:child_process'
const guarded = code => spawnSync(process.execPath, ['--import', path.join(ROOT, 'tests', 'no_network_guard.mjs'), '-e', code], { encoding: 'utf8' }).status
ok(guarded("require('http').createServer().listen(0, '0.0.0.0')") === 97, 'guard blocks listening on all addresses')
ok(guarded("require('http').createServer().listen(0)") === 97, 'guard blocks listening with no address')
ok(guarded("require('dns').lookup('example.com', () => {})") === 97, 'guard blocks name lookups')
ok(guarded("require('http').createServer().listen(0, '127.0.0.1', function () { this.close() })") === 0, 'guard allows loopback listening')
ok(!leaks().length, 'no name, SSN or bank number in any tool answer: ' + leaks().join(', '))
fs.rmSync(tmp, { recursive: true, force: true })
console.log(`identity via MCP: ${n - fail}/${n} checks pass`)
if (fail) process.exit(1)
