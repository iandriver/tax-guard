// The private identity page: values reach the final PDFs and nothing else.
// node tests/identity.test.mjs
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import http from 'node:http'
import { fileURLToPath } from 'node:url'
import { PDFDocument } from 'pdf-lib'
import { fillForms, writeFilled, verifyFilled } from '../mcp/fill_forms.mjs'
import { remoteSession, startIdentity, identityStatus, verifyFinal, badTaxId, badRouting, checkSubmission, IDENTITY_RECEIPT, F1040, HEADERS } from '../mcp/identity.mjs'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
let pass = 0, fail = 0
const ok = (c, m) => { if (c) pass++; else { fail++; console.log('FAIL', m) } }

// --- checks on what the filer types
ok(!badTaxId('123-45-6789') && !badTaxId('123456789'), 'plain SSN accepted')
for (const s of ['000-12-3456', '666-12-3456', '123-00-4567', '123-45-0000', '12345678', '900-12-3456', '1234567890']) ok(badTaxId(s), `bad SSN refused: ${s}`)
ok(!badTaxId('912-70-1234') && !badTaxId('912-94-1234'), 'ITIN ranges accepted')
ok(!badRouting('011000015') && !badRouting('021000021'), 'real routing numbers accepted')
ok(badRouting('011000016') && badRouting('991000015') && badRouting('12345'), 'bad routing refused (check digit, prefix, length)')
{
  const need = { status: 'single', spouse: false, dependents: [], refund: true }
  const r = checkSubmission({ you_first: 'Ann', you_last: 'Lee', you_ssn: '123-45-6789', you_ssn_again: '123456780', street: '1 Main St', city: 'Detroit', state: 'MI', zip: '48201', routing: '011000015', routing_again: '011000015', account: '12345', account_again: '12346', acct_type: 'checking' }, need)
  ok(r.errors.you_ssn_again && r.errors.account_again, 'typing a number twice catches typos')
  const r2 = checkSubmission({ you_first: 'Ann', you_last: '<script>', you_ssn: '123-45-6789', you_ssn_again: '123-45-6789', street: '1 Main St', city: 'Detroit', state: 'XX', zip: '4820' }, need)
  ok(r2.errors.you_last && r2.errors.state && r2.errors.zip && !r2.errors.routing && !r2.value.bank, 'markup, bad state and ZIP refused; leaving the bank empty is allowed')
}

// --- every mapped box exists in its blank IRS form
{
  const man = JSON.parse(fs.readFileSync(path.join(ROOT, 'irs_sources', 'manifest.json'), 'utf8'))
  const { identityFieldNames } = await import('../mcp/identity.mjs')
  for (const doc of ['f1040-2025', ...Object.keys(HEADERS)]) {
    const pdf = await PDFDocument.load(fs.readFileSync(path.join(ROOT, 'irs_sources', man[doc].versions.at(-1).file)))
    const have = new Set(pdf.getForm().getFields().map(x => x.getName()))
    const missing = [...identityFieldNames(doc)].filter(n => !have.has(n))
    ok(!missing.length, `${doc}: every identity box exists (${missing.join(', ')})`)
    if (doc === 'f1040-2025') continue
    // fill the header the way a spouse's own copy and a joint copy would get it
    const { fillIdentity } = await import('../mcp/identity.mjs')
    const v = { you: { first: 'Pat', last: 'Sample', ssn: '123456789' }, spouse: { first: 'Lee', last: 'Other', ssn: '234567891' }, address: {}, dependents: [] }
    const r = await fillIdentity(fs.readFileSync(path.join(ROOT, 'irs_sources', man[doc].versions.at(-1).file)), { doc, person: 'spouse' }, v, { status: 'mfj' })
    const f = (await PDFDocument.load(r.bytes)).getForm()
    const perPerson = ['f1040sse-2025', 'f8606-2025', 'f8889-2025'].includes(doc)
    for (const h of HEADERS[doc]) {
      const ssn = [h.ssn].flat().map(n => f.getTextField(n).getText()).join('')
      ok(f.getTextField(h.name).getText() === (perPerson ? 'Lee Other' : 'Pat Sample & Lee Other') && ssn.replace(/-/g, '') === (perPerson ? '234567891' : '123456789'), `${doc}: header filled for ${perPerson ? 'the spouse' : 'the joint return'}`)
    }
  }
}

// --- drafts for a married couple with a child and a refund
const S = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', 'scenarios_2025.json'), 'utf8'))
const input = structuredClone(S.find(s => s.name.startsWith('2025 child care')).input)
input.w2s[0].box2 = 9000; input.dependents[0].name = 'Kid'
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'idt-'))
const drafts = path.join(tmp, 'drafts'), final = path.join(tmp, 'final')
const r = await fillForms(input); writeFilled(drafts, r, input)

// folder rules
// Cloud or remote sessions: the filer's browser can't reach 127.0.0.1 there, so the page refuses to start.
ok(remoteSession({ CLAUDE_CODE_REMOTE: 'true', DISPLAY: ':0' }, 'linux') !== null, 'Claude Code cloud session refused')
ok(remoteSession({ SSH_CONNECTION: '1 2 3 4' }, 'darwin') !== null, 'SSH session refused')
ok(remoteSession({}, 'linux') !== null, 'Linux with no screen refused')
ok(remoteSession({}, 'darwin') === null && remoteSession({ DISPLAY: ':0' }, 'linux') === null, 'a Mac or a Linux desktop is allowed')
ok(remoteSession({ CLAUDE_CODE_REMOTE: 'true', TAX_GUARD_LOCAL_BROWSER: '1' }, 'linux') === null, 'the filer can override on their own computer')
{ const saved = process.env.TAX_GUARD_LOCAL_BROWSER; delete process.env.TAX_GUARD_LOCAL_BROWSER; process.env.CLAUDE_CODE_REMOTE = 'true'
  let msg = ''; try { await startIdentity({ folder: '/x', finalDir: '/y' }) } catch (e) { msg = e.message }
  ok(/can't be used here/.test(msg) && /type them into the forms by hand/.test(msg), 'startIdentity in a cloud session refuses and says to type into the PDFs by hand')
  process.env.TAX_GUARD_LOCAL_BROWSER = '1'; if (saved === undefined) delete process.env.CLAUDE_CODE_REMOTE }
const refused = async (args, what) => { try { await startIdentity(args); ok(false, what) } catch { ok(true, what) } }
await refused({ folder: drafts, finalDir: path.join(drafts, 'inner') }, 'final folder inside the drafts refused')
await refused({ folder: drafts, finalDir: drafts }, 'final folder = drafts refused')
await refused({ folder: drafts, finalDir: path.join(tmp, 'Dropbox', 'x') }, 'synced final folder refused')
fs.mkdirSync(path.join(tmp, 'full')); fs.writeFileSync(path.join(tmp, 'full', 'a.txt'), 'x')
await refused({ folder: drafts, finalDir: path.join(tmp, 'full') }, 'non-empty final folder refused')

const pg = await startIdentity({ folder: drafts, finalDir: final })
const u = new URL(pg.url)
ok(u.hostname === '127.0.0.1' && u.pathname.length > 40, 'page is on 127.0.0.1 with a long random path')
ok((await startIdentity({ folder: drafts, finalDir: path.join(tmp, 'f2') }).then(() => false, () => true)), 'only one page at a time')

const raw = (opts, body) => new Promise((res, rej) => { const q = http.request({ host: '127.0.0.1', port: u.port, ...opts }, s => { let d = ''; s.on('data', c => d += c); s.on('end', () => res({ status: s.statusCode, headers: s.headers, body: d })) }); q.on('error', rej); if (body) q.write(body); q.end() })
const form = 'application/x-www-form-urlencoded'
ok((await raw({ path: '/wrongtoken' })).status === 404, 'wrong path: 404')
ok((await raw({ path: u.pathname, headers: { Host: `evil.example:${u.port}` } })).status === 421, 'wrong Host header refused (DNS rebinding)')
const g = await raw({ path: u.pathname })
ok(g.status === 200 && /default-src 'none'/.test(g.headers['content-security-policy']) && g.headers['cache-control'] === 'no-store' && g.headers['x-frame-options'] === 'DENY', 'page sent with strict headers')
ok(/Dependent 1 \(Kid\)/.test(g.body) && /Your spouse/.test(g.body) && /direct deposit/i.test(g.body), 'page asks for spouse, the claimed child and the refund account')
const nonce = /name="nonce" value="([^"]+)"/.exec(g.body)[1]
const good = { you_first: 'Pat Q', you_last: 'Sample', you_ssn: '123-45-6789', you_ssn_again: '123-45-6789', you_occupation: 'Engineer',
  spouse_first: 'Lee', spouse_last: 'Sample', spouse_ssn: '234-56-7891', spouse_ssn_again: '234567891',
  street: '100 Elm Street', apt: '4B', city: 'Ann Arbor', state: 'mi', zip: '48104',
  dep0_first: 'Robin', dep0_last: 'Sample', dep0_ssn: '345-67-8912', dep0_ssn_again: '345678912', dep0_rel: 'Daughter',
  routing: '011000015', routing_again: '011000015', account: '000123456789', account_again: '000123456789', acct_type: 'savings', phone: '313-555-0100' }
const post = (fields, headers = {}) => raw({ path: u.pathname, method: 'POST', headers: { 'Content-Type': form, Origin: u.origin, ...headers } }, new URLSearchParams(fields).toString())
ok((await raw({ path: u.pathname, method: 'POST', headers: { 'Content-Type': form } }, new URLSearchParams({ ...good, nonce }).toString())).status === 403, 'post with no Origin header (a script, not the page) refused')
ok((await post({ ...good })).status === 403, 'post without the page\'s one-time code refused')
ok((await post({ ...good, nonce }, { Origin: 'https://evil.example' })).status === 403, 'post from another site refused')
const g2 = await raw({ path: u.pathname }); const n2 = /name="nonce" value="([^"]+)"/.exec(g2.body)[1]
const badTry = await post({ ...good, you_ssn: '666-12-3456', you_ssn_again: '666-12-3456', nonce: n2 })
ok(badTry.status === 400 && /need a fix/.test(badTry.body) && !badTry.body.includes('666-12-3456') && !badTry.body.includes('000123456789') && badTry.body.includes('Ann Arbor'), 'bad SSN: page asks again, keeps the address, never echoes numbers')
ok(identityStatus().state === 'waiting', 'still waiting after a bad try')
const n3 = /name="nonce" value="([^"]+)"/.exec(badTry.body)[1]
ok((await post({ ...good, nonce: n2 })).status === 403, 'a used code is refused')
const sent = await post({ ...good, nonce: n3 })
ok(sent.status === 200 && /Done/.test(sent.body), 'good submit accepted')
const result = await pg.done
ok(result.state === 'done', 'page reports done')
const reachable = await raw({ path: u.pathname }).then(() => true, () => false)
ok(!reachable, 'server closed after one use')

// --- what reached the forms, and what did not
const secrets = ['123456789', '123-45-6789', '234567891', '234-56-7891', '345678912', '345-67-8912', '011000015', '000123456789', 'Pat Q', 'Robin', 'Elm Street', '313', 'Ann Arbor']
const leak = s => secrets.filter(x => s.includes(x))
ok(!leak(JSON.stringify(result)).length, 'status sent to the assistant holds no identity values: ' + leak(JSON.stringify(result)))
ok(!leak(JSON.stringify(identityStatus())).length, 'status tool holds no identity values')
const recText = fs.readFileSync(path.join(final, IDENTITY_RECEIPT), 'utf8')
ok(!leak(recText).length && !/[0-9a-f]{64}"/.test(recText.replace(/"drafts_receipt_sha256": "[0-9a-f]{64}"/, '')), 'identity receipt holds no values and no fingerprints of them')
ok((fs.statSync(final).mode & 0o777) === 0o700 && fs.readdirSync(final).every(n => (fs.statSync(path.join(final, n)).mode & 0o777) === 0o600), 'final folder 700, files 600')

const read = async (dir, file) => (await PDFDocument.load(fs.readFileSync(path.join(dir, file)))).getForm()
const f = await read(final, 'f1040_2025.pdf'); const t = n => f.getTextField(n).getText() ?? ''
ok(t(F1040.you.ssn) === '123456789' && t(F1040.spouse.ssn) === '234567891' && t(F1040.you.first) === 'Pat Q' && t(F1040.spouse.last) === 'Sample', '1040 names and SSNs filled')
ok(t(F1040.address.state) === 'MI' && t(F1040.address.zip) === '48104' && t(F1040.address.apt) === '4B', '1040 address filled')
ok(f.getCheckBox(F1040.status.mfj).isChecked() && !f.getCheckBox(F1040.status.single).isChecked(), 'filing status box: married filing jointly')
const D = F1040.dependent(0)
ok(t(D.first) === 'Robin' && t(D.ssn) === '345678912' && t(D.relationship) === 'Daughter' && !t(F1040.dependent(1).first), 'dependent row 1 filled, row 2 empty')
ok(t(F1040.bank.routing) === '011000015' && t(F1040.bank.account) === '000123456789' && f.getCheckBox(F1040.bank.savings).isChecked(), 'refund account filled')
ok(t(F1040.occupation.you) === 'Engineer' && t(F1040.phone) === '3135550100' && !t(F1040.ipPin.you), 'optional items: filled when given, blank when not')
const others = fs.readdirSync(final).filter(n => n.endsWith('.pdf') && n !== 'f1040_2025.pdf')
ok(others.length >= 2, 'other forms present: ' + others.join(', '))
for (const n of others) {
  const doc = n.replace(/(_[a-z0-9]+)?_2025\.pdf$/, '-2025'); const h = HEADERS[doc][0]; const ff = await read(final, n)
  ok(ff.getTextField(h.name).getText() === 'Pat Q & Lee Sample' && ff.getTextField(h.ssn).getText() === '123-45-6789', `${n}: names and SSN at the top`)
}
const df = await read(drafts, 'f1040_2025.pdf')
ok(!df.getTextField(F1040.you.ssn).getText() && !df.getTextField(F1040.address.street).getText(), 'drafts still have no identity')
ok((await verifyFilled(drafts)).verdict.startsWith('Matches'), 'drafts still match their receipt')

// --- checking the finished folder
const v1 = await verifyFinal(final)
ok(v1.verdict.startsWith('The finished forms match'), 'finished forms verify: ' + v1.verdict)
ok(!leak(JSON.stringify(v1)).length, 'verify result holds no identity values')
{ // change an amount in the finished 1040: caught, and reported by box name only
  const p = path.join(final, 'f1040_2025.pdf'); const pdf = await PDFDocument.load(fs.readFileSync(p))
  const line1a = JSON.parse(fs.readFileSync(path.join(ROOT, 'mcp', 'fill2025_fields.json'), 'utf8'))['f1040-2025'].lines['1a']
  pdf.getForm().getTextField(line1a).setText('999,999'); fs.writeFileSync(p, await pdf.save())
  const v2 = await verifyFinal(final)
  ok(!v2.verdict.startsWith('The finished') && v2.files[0].changed_boxes?.length === 1 && !JSON.stringify(v2).includes('999,999'), 'edited amount in the finished form caught, value not echoed')
}

// --- time-out: nothing written
const pg2 = await startIdentity({ folder: drafts, finalDir: path.join(tmp, 'final2'), timeoutMs: 150 })
const r2 = await pg2.done
ok(r2.state === 'expired' && fs.readdirSync(path.join(tmp, 'final2')).length === 0, 'page times out and writes nothing')
// too many bad requests close it
const pg3 = await startIdentity({ folder: drafts, finalDir: path.join(tmp, 'final3'), maxBadRequests: 3 })
const u3 = new URL(pg3.url)
for (let i = 0; i < 3; i++) await new Promise(res => http.get({ host: '127.0.0.1', port: u3.port, path: '/guess' + i }, s => { s.resume(); s.on('end', res) }).on('error', res))
ok((await pg3.done).state === 'closed', 'guessing the path closes the page')

fs.rmSync(tmp, { recursive: true, force: true })
console.log(`identity: ${pass} passed, ${fail} failed`)
process.exit(fail ? 1 : 0)
