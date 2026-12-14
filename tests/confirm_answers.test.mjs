// The answer check page (mcp/confirm_answers.mjs): the filer, not the assistant, confirms each yes/no answer.
//  1. Every yes/no answer in every scenario (both years) shows the filer a plain question, never a raw input name.
//  2. The page: Right on every row gives a confirmation; any Wrong gives none and lists the rows; a changed answer
//     voids the confirmation; wrong Host, missing Origin, cross-site posts, reused form codes and a second page are refused.
//  3. In a remote session the page is refused, and tax_fill_forms fills but says the answers were not checked.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import http from 'node:http'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import { confirmPage } from './identity_helper.mjs'
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..')
const server = path.resolve(process.argv[2] || path.join(ROOT, 'mcp', 'server.mjs'))
let fail = 0, n = 0
const ok = (c, m) => { n++; if (!c) { fail++; console.log('FAIL', m) } }
const get = url => new Promise((res, rej) => http.get(url, s => { let d = ''; s.on('data', c => d += c); s.on('end', () => res({ status: s.statusCode, body: d })) }).on('error', rej))
const post = (url, body, headers = {}) => new Promise((res, rej) => {
  const u = new URL(url)
  const q = http.request({ host: u.hostname, port: u.port, path: u.pathname, method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded', ...headers } },
    s => { let d = ''; s.on('data', c => d += c); s.on('end', () => res({ status: s.statusCode, body: d })) })
  q.on('error', rej); q.write(body); q.end()
})
async function connect(env) {
  const c = new Client({ name: 'confirm', version: '1' })
  await c.connect(new StdioClientTransport({ command: process.execPath, args: [server], stderr: 'ignore', env: { ...process.env, TAX_GUARD_NO_BROWSER: '1', ...env } }))
  const call = async (name, args) => { const r = await c.callTool({ name, arguments: args }, undefined, { timeout: 120000 }); const t = r.content[0].text; let j = null; try { j = JSON.parse(t) } catch {} return { r, t, j } }
  return { c, call }
}
const { c, call } = await connect({ TAX_GUARD_LOCAL_BROWSER: '1' })

// 1. every row reads as a question for the filer
let rows = 0, scen = 0
for (const [file, year] of [['scenarios.json', 2026], ['scenarios_2025.json', 2025]]) {
  for (const s of JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', file), 'utf8'))) {
    const a = await call('tax_confirm_answers', { ...s.input, taxYear: year })
    if (a.r.isError) { ok(false, `${s.name}: ${a.t.slice(0, 200)}`); continue }
    scen++
    const page = (await get(a.j.link)).body
    for (const m of page.matchAll(/<tr><td>(.*?)<\/td><td class="v">/g)) {
      rows++
      const t = m[1]
      ok(!/^[A-Za-z0-9_]+(\[\d+\])?([.\[][A-Za-z0-9_\]]+)*$/.test(t) && !/^(Ask|Never)\b|\bAsk;/.test(t) && t.length > 12, `${s.name}: row reads as a raw name or an instruction to the assistant: ${t}`)
    }
    await confirmPage(a.j.link, { wrongRows: [0] })   // close it
  }
}
ok(rows > 2000, `rows checked: ${rows}`)

// 2. the page
const S = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', 'scenarios_2025.json'), 'utf8'))
const input = structuredClone(S.find(s => s.name.startsWith('2025 child care')).input)
{
  const a = await call('tax_confirm_answers', { ...input, taxYear: 2025 })
  const second = await call('tax_confirm_answers', { ...input, taxYear: 2025 })
  ok(second.r.isError && /already open/.test(second.t), 'a second page is refused while one is open')
  const port = new URL(a.j.link).port, origin = `http://127.0.0.1:${port}`
  ok((await new Promise(res => http.get({ host: '127.0.0.1', port, path: new URL(a.j.link).pathname, headers: { Host: `evil.example:${port}` } }, s => res(s.statusCode)))) === 421, 'wrong Host refused')
  ok((await get(`${origin}/not-the-token`)).status === 404, 'wrong path refused')
  const g = await get(a.j.link)
  const nonce = /name="nonce" value="([^"]+)"/.exec(g.body)[1]
  const n = [...g.body.matchAll(/name="a(\d+)" value="ok"/g)].length
  const all = Object.fromEntries([...Array(n).keys()].map(i => [`a${i}`, 'ok']))
  ok((await post(a.j.link, new URLSearchParams({ ...all, nonce }).toString())).status === 403, 'no Origin header: refused')
  ok((await post(a.j.link, new URLSearchParams({ ...all, nonce }).toString(), { Origin: 'https://evil.example' })).status === 403, 'other Origin: refused')
  ok((await post(a.j.link, new URLSearchParams({ ...all, nonce }).toString(), { Origin: origin, 'Sec-Fetch-Site': 'cross-site' })).status === 403, 'cross-site post: refused')
  const partial = { ...all }; delete partial[`a${n - 1}`]
  const g2 = await get(a.j.link); const nonce2 = /name="nonce" value="([^"]+)"/.exec(g2.body)[1]
  const p = await post(a.j.link, new URLSearchParams({ ...partial, nonce: nonce2 }).toString(), { Origin: origin })
  ok(p.status === 400 && /1 left/.test(p.body), 'an unmarked row is sent back')
  ok((await post(a.j.link, new URLSearchParams({ ...all, nonce: nonce2 }).toString(), { Origin: origin })).status === 403, 'a used form code is refused')
  ok((await call('tax_confirm_answers_status', {})).j?.state === 'waiting', 'still waiting after refused posts')
  const g3 = await get(a.j.link); const nonce3 = /name="nonce" value="([^"]+)"/.exec(g3.body)[1]
  ok((await post(a.j.link, new URLSearchParams({ ...all, a2: 'wrong', nonce: nonce3 }).toString(), { Origin: origin })).status === 200, 'filer marks row 3 wrong')
  const st = await call('tax_confirm_answers_status', {})
  ok(st.j?.state === 'rejected' && st.j.wrong?.length === 1 && !st.j.answers_confirmation, 'rejected, one wrong row, no confirmation')
  ok(await get(a.j.link).then(r => r.status === 410, e => e.code === 'ECONNREFUSED'), 'the page is gone afterwards')
}
{
  const a = await call('tax_confirm_answers', { ...input, taxYear: 2025 })
  await confirmPage(a.j.link)
  const conf = (await call('tax_confirm_answers_status', {})).j.answers_confirmation
  const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'confirm-')))
  for (const [what, change] of [['a yes/no answer', x => { x.answers.hasForeignAccountOrTrust = !x.answers.hasForeignAccountOrTrust }],
    ['the filing status', x => { x.filingStatus = 'mfs' }], ['a dependent answer', x => { x.dependents[0].livedWithYouOverHalfYear = false }],
    ['an unusual number marked checked', x => { x.confirmedUnusual = ['w2s[0].box1missing'] }]]) {
    const x = structuredClone(input); change(x)
    const r = await call('tax_fill_forms', { ...x, taxYear: 2025, outDir: path.join(tmp, 'o'), answersConfirmation: conf })
    ok(r.r.isError && /changed since/.test(r.t), `changing ${what} voids the confirmation`)
  }
  const forged = await call('tax_fill_forms', { ...input, taxYear: 2025, outDir: path.join(tmp, 'o'), answersConfirmation: 'A'.repeat(43) })
  ok(forged.r.isError && /changed since/.test(forged.t), 'a made-up confirmation is refused')
  const good = await call('tax_fill_forms', { ...input, taxYear: 2025, outDir: path.join(tmp, 'o'), answersConfirmation: conf })
  ok(!good.r.isError && good.j.answers_checked_by_filer === true, 'the real confirmation fills')
  fs.rmSync(tmp, { recursive: true, force: true })
}
await c.close()
// a confirmation from another server process (another session) does not carry over
{
  const { c: c2, call: call2 } = await connect({ TAX_GUARD_LOCAL_BROWSER: '1' })
  const a = await call2('tax_confirm_answers', { ...input, taxYear: 2025 }); await confirmPage(a.j.link)
  const conf = (await call2('tax_confirm_answers_status', {})).j.answers_confirmation
  await c2.close()
  const { c: c3, call: call3 } = await connect({ TAX_GUARD_LOCAL_BROWSER: '1' })
  const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'confirm-')))
  const r = await call3('tax_fill_forms', { ...input, taxYear: 2025, outDir: path.join(tmp, 'o'), answersConfirmation: conf })
  ok(r.r.isError, 'a confirmation from another session is refused')
  await c3.close(); fs.rmSync(tmp, { recursive: true, force: true })
}
// 3. remote session
{
  const env = { ...process.env }; delete env.TAX_GUARD_LOCAL_BROWSER
  const c4 = new Client({ name: 'confirm', version: '1' })
  await c4.connect(new StdioClientTransport({ command: process.execPath, args: [server], stderr: 'ignore', env: { ...env, CLAUDE_CODE_REMOTE: '1', TAX_GUARD_NO_BROWSER: '1' } }))
  const call4 = async (name, args) => { const r = await c4.callTool({ name, arguments: args }, undefined, { timeout: 120000 }); const t = r.content[0].text; let j = null; try { j = JSON.parse(t) } catch {} return { r, t, j } }
  const a = await call4('tax_confirm_answers', { ...input, taxYear: 2025 })
  ok(a.r.isError && /cloud session/.test(a.t) && !/127\.0\.0\.1/.test(a.t), 'remote: the page is refused, no link')
  const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'confirm-')))
  const f = await call4('tax_fill_forms', { ...input, taxYear: 2025, outDir: path.join(tmp, 'o') })
  ok(!f.r.isError && f.j.answers_checked_by_filer === false && /lists every yes\/no answer/.test(f.j.answers_not_checked), 'remote: fills, and says the answers were not checked')
  ok(/## Your answers/.test(fs.readFileSync(path.join(tmp, 'o', 'how_each_line_was_figured.md'), 'utf8')), 'remote: the explain page lists every answer')
  await c4.close(); fs.rmSync(tmp, { recursive: true, force: true })
}
console.log(`answer check: ${n - fail}/${n} checks pass (${scen} scenarios, ${rows} answer rows read as plain questions).`)
if (fail) process.exit(1)
