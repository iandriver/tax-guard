// IP PIN advice: the right route for each filer, the yearly online outage, and over MCP: no field can carry a PIN,
// and the suggestion appears once, only on a finished return.
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { ipPinAdvice, onlineOutage, SITUATIONS } from '../mcp/ip_pin.mjs'
let n = 0, fail = 0
const ok = (c, m) => { n++; if (!c) { fail++; console.log('FAIL', m) } }
const day = s => new Date(s + 'T12:00:00')
const routes = (a, d = '2027-02-10') => ipPinAdvice({ situation: 'get_one', ...a }, day(d)).routes.map(r => r.route.split(' ')[0]).join()

for (const [d, down] of [['2026-11-15', false], ['2026-11-16', true], ['2027-01-01', true], ['2027-01-15', true], ['2027-01-16', false], ['2027-06-01', false]]) ok(onlineOutage(day(d)) === down, `online system ${down ? 'down' : 'up'} on ${d}`)
ok(routes({}) === 'IRS,Form,In', 'online first, then Form 15227, then in person')
ok(routes({ canUseOnlineAccount: false }) === 'Form,In', 'no online account: Form 15227 first')
ok(routes({ under18: true }) === 'Form,In', 'under 18: never online')
ok(routes({ lastFiledAgi: 83999, lastFiledJointly: false }) === 'IRS,Form,In' && routes({ lastFiledAgi: 84000, lastFiledJointly: false }) === 'IRS,In', 'Form 15227 needs AGI under $84,000')
ok(routes({ lastFiledAgi: 120000, lastFiledJointly: true }) === 'IRS,Form,In' && routes({ lastFiledAgi: 168000, lastFiledJointly: true }) === 'IRS,In', '$168,000 when that return was joint')
ok(routes({ lastFiledAgi: 120000 }) === 'IRS,Form,In', 'AGI without the filing status: Form 15227 stays listed with both limits')
const jan1 = ipPinAdvice({ situation: 'get_one' }, day('2027-01-01'))
ok(jan1.routes[0].offline_now && /mid-January/.test(jan1.steps.join()), 'during the outage it says so and suggests waiting')
ok(!ipPinAdvice({ situation: 'get_one' }, day('2027-02-10')).routes[0].offline_now, 'no outage note in February')
ok(/phone you/.test(jan1.routes[1].watch_for), 'warns that the real Form 15227 call checks identity, not the PIN')
for (const s of SITUATIONS) { const a = ipPinAdvice({ situation: s }, day('2027-02-10')); ok(/never calls, texts or emails/.test(a.safety[0]) && a.official_pages.every(u => u.startsWith('https://www.irs.gov/')), `${s}: scam warning and irs.gov links only`) }

const c = new Client({ name: 'ip-pin', version: '1' })
const server = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'mcp', 'server.mjs')
await c.connect(new StdioClientTransport({ command: process.execPath, args: [server] }))
const call = async (name, args) => { const r = await c.callTool({ name, arguments: args }); const t = r.content[0].text; let j = null; try { j = JSON.parse(t) } catch {} return { err: !!r.isError, t, j } }
for (const s of SITUATIONS) { const r = await call('tax_ip_pin', { situation: s }); ok(!r.err && r.j.citations.length && r.j.citations.every(x => x.sources.length), `${s}: cites IRS sources`) }
const given = await call('tax_ip_pin', { situation: 'get_one', pin: '123456' }).catch(e => ({ err: true, t: String(e) }))
ok(given.err && !given.t.includes('123456'), 'a PIN is refused and not echoed')
const W2 = { employer: 'E', box1: 60000, box2: 7200, box3: 60000, box4: 3720, box5: 60000, box6: 870 }
const answers = { hasForeignAccountOrTrust: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOutOfScopeInterestItems: false, hasOtherIncomeOrAdjustments: false,
  youBornBefore1962: false, schedule1AValidSsn: true, owesScheduleTwoPartOne: false, hasOtherNonrefundableCredits: false, eicFilerConditions: true, eicQualifyingChildOfAnother: false, eicChildlessAgeHome: false }
const input = { filingStatus: 'single', w2s: [W2], answers, deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false } }
const open = await call('tax1099_prepare', { ...input, answers: {} })
ok(open.j.complete === false && !open.j.before_filing, 'no suggestion while questions are open')
const first = await call('tax1099_prepare', input), second = await call('tax1099_prepare', input)
ok(first.j.complete === true && /Identity Protection PIN/.test(first.j.before_filing), 'suggested with the first finished return')
ok(second.j.complete === true && !second.j.before_filing, 'not repeated')
await c.close()
console.log(`IP PIN: ${n - fail}/${n} pass`)
process.exit(fail ? 1 : 0)
