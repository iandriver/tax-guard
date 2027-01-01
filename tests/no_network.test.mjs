// The privacy promise, tested: run the MCP server with the network blocked (tests/no_network_guard.mjs), child processes
// and workers forbidden and file writes allowed only in one temp folder (Node's permission model), then call every tool.
// Also checks that filled forms are owner-only, that synced folders are refused, and that the first answer carries the
// privacy notice. Usage: node tests/no_network.test.mjs [path to server.mjs or server.bundle.mjs]
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import { submitPage, confirmPage, SECRETS } from './identity_helper.mjs'
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..')
const server = path.resolve(process.argv[2] || path.join(ROOT, 'mcp', 'server.mjs'))
const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'nonet-')))
let fail = 0, n = 0
const ok = (c, m) => { n++; if (!c) { fail++; console.log('FAIL', m) } }
let stderr = ''
const transport = new StdioClientTransport({ command: process.execPath, stderr: 'pipe', env: { ...process.env, TAX_GUARD_LOCAL_BROWSER: '1' },
  args: ['--permission', '--allow-fs-read=*', `--allow-fs-write=${tmp}`, '--import', path.join(ROOT, 'tests', 'no_network_guard.mjs'), server] })
transport.stderr?.on('data', d => { stderr += d })
const c = new Client({ name: 'nonet', version: '1' })
await c.connect(transport)
const call = async (name, args) => { const r = await c.callTool({ name, arguments: args }); const t = r.content[0].text; let j = null; try { j = JSON.parse(t) } catch {} return { r, t, j } }
const tools = (await c.listTools()).tools.map(t => t.name)
const answers = { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherIncomeOrAdjustments: false, niitOtherItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, youBornBefore1962: false }
const base = { filingStatus: 'single', w2s: [{ box1: 60000, box2: 4000, box3: 60000, box5: 60000 }], interest: [{ box1: 30000 }], answers, deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false } }

const first = await call('tax1099_prepare', base)
ok(first.j?.privacy_notice?.check_your_settings?.length >= 4, 'first answer carries the privacy notice')
const second = await call('tax1099_prepare', base)
ok(second.j?.privacy && !second.j.privacy_notice, 'later answers carry the short reminder only')
ok((await call('tax_ip_pin', { situation: 'get_one' })).j?.routes, 'tax_ip_pin')
ok((await call('tax_privacy', {})).j?.check_your_settings, 'tax_privacy')
ok((await call('tax_estimated_tax', { ...base, priorYear: { tax: 9000, agi: 80000 }, estimatedPayments: [{ date: '2026-09-20', amount: 2000 }] })).j?.form2210, 'tax_estimated_tax')
ok((await call('tax_check_sales', { trades: [{ id: 'b', date: '2026-01-05', action: 'buy', symbol: 'ABC', shares: 10, amount: 2000 }, { date: '2026-06-10', action: 'sell', symbol: 'ABC', shares: 10, amount: 1500, lot: 'b', reportedWash: 0 },
  { date: '2026-06-20', action: 'buy', symbol: 'ABC', shares: 10, amount: 1500, accountType: 'roth_ira' }] })).j?.totals?.washSaleFound === 500, 'tax_check_sales')
ok((await call('tax_what_if', { ...base, scenarios: [{ name: 'raise', patch: { w2s: [{ box1: 65000, box2: 4500, box3: 65000, box5: 65000 }] } }] })).j?.scenarios?.[0]?.vsBase, 'tax_what_if')
ok((await call('tax_ira_basis', { mode: 'start', record: { year: 2025, people: { you: { traditionalBasis: 6000 } } } })).j?.form8606, 'tax_ira_basis')
ok(!(await call('tax1099_box_rule', { form: '1099-INT', box: '1' })).r.isError, 'tax1099_box_rule')
ok(!(await call('tax1099_get_rule', { id: 'est.penalty' })).r.isError, 'tax1099_get_rule')
ok(!(await call('tax1099_coverage', {})).r.isError, 'tax1099_coverage')
ok(!(await call('tax_prediction_markets', { ...base, contracts: { wins: 5000, losses: 3000 } })).r.isError, 'tax_prediction_markets')
ok(!(await call('tax_import_forms', { paths: [path.join(ROOT, 'tests', 'fixtures', 'household_fdx.json')] })).r.isError, 'tax_import_forms')
ok(!(await call('tax1099_check_answer', { ...base, proposed: { form1040Line11a: 90000 } })).r.isError, 'tax1099_check_answer')
const csv = path.join(tmp, 'pm.csv'); fs.writeFileSync(csv, 'market,closed,profit\nRain in NYC,2026-05-01,120.50\nFed cut,2026-09-18,-40\n')
ok(!(await call('tax_import_pm_statement', { paths: [csv] })).r.isError, 'tax_import_pm_statement')
const man = JSON.parse(fs.readFileSync(path.join(ROOT, 'irs_sources', 'manifest.json'), 'utf8'))
const blank1040 = path.join(ROOT, 'irs_sources', man['f1040-2025'].versions.at(-1).file)
const prior = await call('tax_import_prior_return', { paths: [blank1040] })
ok(prior.j || prior.r.isError, 'tax_import_prior_return ran (a blank form may be reported, not read)')
// fill 2025 forms into the one writable folder, then verify them
const S = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', 'scenarios_2025.json'), 'utf8'))
const s25 = S.find(s => /^Layer 16: Early Roth payout of earnings/.test(s.name)) || S[0]
const out = path.join(tmp, 'forms')
const ca = await call('tax_confirm_answers', { ...s25.input, taxYear: 2025 })
ok(ca.j?.link?.startsWith('http://127.0.0.1:'), 'tax_confirm_answers opened a loopback page: ' + ca.t.slice(0, 200))
await confirmPage(ca.j.link)
const conf = (await call('tax_confirm_answers_status', {})).j?.answers_confirmation
ok(conf, 'tax_confirm_answers_status: confirmed')
const filled = await call('tax_fill_forms', { ...s25.input, taxYear: 2025, outDir: out, answersConfirmation: conf })
ok(!filled.r.isError && fs.existsSync(path.join(out, 'filing_receipt.json')), 'tax_fill_forms wrote forms: ' + filled.t.slice(0, 200))
if (fs.existsSync(out)) {
  ok((fs.statSync(out).mode & 0o777) === 0o700, 'forms folder is owner-only')
  for (const f of fs.readdirSync(out)) ok((fs.statSync(path.join(out, f)).mode & 0o777) === 0o600, `${f} is owner-only`)
}
ok(!(await call('tax_verify_filled_forms', { folder: out })).r.isError, 'tax_verify_filled_forms')
// the private identity page: loopback only, and its answers carry no identity values
const idt = await call('tax_add_identity', { folder: out, finalDir: path.join(tmp, 'final') })
ok(idt.j?.link?.startsWith('http://127.0.0.1:'), 'tax_add_identity opened a loopback page: ' + idt.t.slice(0, 200))
if (idt.j?.link) { const sp = await submitPage(idt.j.link); ok(sp.status === 200, 'identity page accepted the filer\'s details: ' + sp.status + ' ' + (sp.body.match(/class="err">[^<]+/g) || []).join(' ')) }
const ids = await call('tax_add_identity_status', {})
ok(ids.j?.state === 'done' && !SECRETS.some(x => (idt.t + ids.t).includes(x)), 'tax_add_identity_status: done, no identity values in answers')
const synced = await call('tax_fill_forms', { ...s25.input, taxYear: 2025, outDir: path.join(tmp, 'Dropbox', 'taxes'), answersConfirmation: conf })
ok(synced.r.isError && /Refusing/.test(synced.t) && !fs.existsSync(path.join(tmp, 'Dropbox')), 'a Dropbox folder is refused')
const elsewhere = await call('tax_fill_forms', { ...s25.input, taxYear: 2025, outDir: path.join(os.homedir(), 'nonet-should-not-exist'), answersConfirmation: conf })
ok(elsewhere.r.isError, 'writing outside the allowed folder is blocked by the permission model')
ok(!/NETWORK ATTEMPT/.test(stderr), 'no network attempt: ' + stderr.slice(0, 300))
const called = ['tax1099_check_answer', 'tax_import_pm_statement', 'tax_import_prior_return', 'tax1099_prepare', 'tax_privacy', 'tax_estimated_tax', 'tax_ira_basis', 'tax1099_box_rule', 'tax1099_get_rule', 'tax1099_coverage', 'tax_prediction_markets', 'tax_import_forms', 'tax_confirm_answers', 'tax_confirm_answers_status', 'tax_fill_forms', 'tax_verify_filled_forms', 'tax_add_identity', 'tax_add_identity_status', 'tax_check_sales', 'tax_what_if', 'tax_ip_pin']
const skipped = tools.filter(t => !called.includes(t))
await c.close()
fs.rmSync(tmp, { recursive: true, force: true })
console.log(`no network: ${n - fail}/${n} checks pass, ${called.length} of ${tools.length} tools run with the network and child processes blocked${skipped.length ? ` (not run here: ${skipped.join(', ')}; they read only the files they are given)` : ''}.`)
if (fail) process.exit(1)
