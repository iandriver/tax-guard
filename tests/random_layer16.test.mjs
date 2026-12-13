// Check 4 for layer 16: random payment histories, mcp/estimated_tax.mjs (a walk over dated payments) vs.
// tests/reference_layer16.py (Form 2210 Section A column by column, then the penalty worksheet; 1040-ES lines 12-14).
// Also a few fixed cases from the Form 2210 instructions. TAX_YEAR=2025 runs the 2025 form.
import { execFileSync } from 'node:child_process'
import { form2210, form1040es } from '../mcp/estimated_tax.mjs'
const YEAR = Number(process.env.TAX_YEAR || 2026)
const N = Number(process.argv[2] || 3000)
let seed = 20261216   // mulberry32
const rnd = () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.3) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const yes = p => rnd() < p
const iso = t => new Date(t).toISOString().slice(0, 10)
const randDate = () => iso(Date.UTC(YEAR, 0, 1) + Math.floor(rnd() * 500) * 86400000)   // Jan 1 of the year to mid-May next year
const dueDates = YEAR === 2026 ? ['2026-04-15', '2026-06-15', '2026-09-15', '2027-01-15'] : ['2025-04-15', '2025-06-15', '2025-09-15', '2026-01-15']

let fails = 0, owing = 0, esRequired = 0
const fail = (id, what, a, b) => { if (fails++ < 15) console.log(`#${id} ${what}: module ${JSON.stringify(a)} reference ${JSON.stringify(b)}`) }

// Fixed: Form 2210 instructions Example 3 (installments of $4,000; payments 04/30 $2,000, 06/15 $3,000, 09/15 $4,000,
// 01/15 $4,000). Column (a) is paid 15 and 61 days late (Example 4); line 1b column (b) 09/15 $3,000; column (c) 01/15 $3,000.
{
  const Y = YEAR, pay = (m, dd, a) => ({ date: `${m >= 4 ? Y : Y + 1}-${String(m).padStart(2, '0')}-${dd}`, amount: a })
  const r = form2210({ line22: 20000, otherTaxParts: {}, refundableParts: {}, withholdingParts: { w: 0 }, filingStatus: 'single' },
    { priorYear: { tax: 16000, agi: 100000 }, estimatedPayments: [pay(4, 30, 2000), pay(6, 15, 3000), pay(9, 15, 4000), pay(1, 15, 4000)], paidWithReturn: 7000 }, YEAR)
  const a = r.worksheet.filter(w => w.column === 'a').map(w => w.days)
  const col = r.partIII.columns.map(c => c.line17)
  if (JSON.stringify(col) !== JSON.stringify([4000, 3000, 3000, 3000])) fail('ex3', 'line 17', col, [4000, 3000, 3000, 3000])
  if (JSON.stringify(a) !== JSON.stringify([15, 61])) fail('ex4', 'column (a) days', a, [15, 61])
  const b = r.worksheet.filter(w => w.column === 'b' && w.paidBy.includes(`${Y}-09-15`)).reduce((s, w) => s + w.underpayment, 0) / 2
  if (b !== 3000) fail('ex3', 'column (b) paid by 09/15', b, 3000)
}
// Fixed: Table 2 total days when nothing is paid until April 15: (a) 76, 92, 92, 105; (b) 15, 92, 92, 105; (c) 15, 92, 105; (d) 90
{
  const r = form2210({ line22: 8000, otherTaxParts: {}, refundableParts: {}, withholdingParts: { w: 0 }, filingStatus: 'single' }, { priorYear: { tax: 8000, agi: 1 } }, YEAR)
  const got = 'abcd'.split('').map(k => r.worksheet.filter(w => w.column === k).map(w => w.days))
  const want = [[76, 92, 92, 105], [15, 92, 92, 105], [15, 92, 105], [90]]
  if (JSON.stringify(got) !== JSON.stringify(want)) fail('table2', 'days', got, want)
}

const cases = [], mods = {}
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh'])
  const line22 = yes(0.1) ? amt(1500) : amt(pick([10000, 40000, 150000]))
  const otherTaxes = yes(0.3) ? amt(8000) : 0, refundable = yes(0.15) ? amt(3000) : 0
  const tax = line22 + otherTaxes - refundable
  const withholding = yes(0.2) ? 0 : yes(0.3) ? amt(Math.max(tax, 100) * 1.1) : amt(Math.max(tax, 100) * 0.6)
  const prior = yes(0.08) ? null : { tax: yes(0.05) ? 0 : amt(Math.max(tax, 1000) * 1.3), agi: amt(pick([100000, 300000])) }
  const payments = Array.from({ length: Math.floor(rnd() * 5) }, () => ({ date: yes(0.4) ? pick(dueDates) : randDate(), amount: 1 + amt(Math.max(tax, 400) / 3) }))
  const overpaymentApplied = yes(0.15) ? amt(3000) : 0
  const filingDate = yes(0.5) ? null : yes(0.1) ? `${YEAR + 1}-01-${10 + Math.floor(rnd() * 21)}` : randDate()
  const paidWithReturn = yes(0.2) ? amt(tax) : null
  const agi = amt(pick([60000, 200000]))
  const es = yes(0.7) ? { ...(yes(0.6) ? { expectedTax: amt(tax * 1.5 + 1) } : {}), ...(yes(0.5) ? { expectedWithholding: amt(withholding * 1.3 + 1) } : {}) } : null
  const c = { id, year: YEAR, line22, otherTaxes, refundable, withholding, filingStatus, prior, payments, overpaymentApplied, filingDate, paidWithReturn, agi, es }
  cases.push(c)
  const nums = { line22, otherTaxParts: { t: otherTaxes }, refundableParts: { r: refundable }, withholdingParts: { w: withholding }, filingStatus }
  const opts = { estimatedPayments: payments, priorYearOverpaymentApplied: overpaymentApplied,
    ...(prior ? { priorYear: prior } : { noPriorReturn: true }), ...(filingDate ? { filingDate } : {}), ...(paidWithReturn !== null ? { paidWithReturn } : {}) }
  const f = form2210(nums, opts, YEAR)
  mods[id] = { f, es: es ? form1040es({ ...f, agi, filingStatus }, es, YEAR) : null }
}
const ref = execFileSync('python3', ['tests/reference_layer16.py'], { input: cases.map(c => JSON.stringify(c)).join('\n') }).toString().trim().split('\n').map(l => JSON.parse(l))
for (const r of ref) {
  const { f, es } = mods[r.id]
  for (const k of ['4', '5', '6', '7', '8', '9']) {
    const m = f.part1[`line${k}`] ?? null, x = r.part1[k]
    if (x !== null && Math.abs(m - x) > 0.005) fail(r.id, `Part I line ${k}`, m, x)
  }
  if (r.line17) {
    const m = f.partIII?.columns.map(c => c.line17)
    if (!m || m.some((v, i) => Math.abs(v - r.line17[i]) > 0.005)) fail(r.id, 'line 17', m, r.line17)
  }
  const n = f.worksheet?.length || 1
  if (Math.abs((f.penaltyCents || 0) - r.penalty) > 0.01 * n) fail(r.id, 'penalty', f.penaltyCents || 0, r.penalty)
  if (r.owes) owing++
  if (r.es) {
    if (es.required !== r.es.required) fail(r.id, '1040-ES required', es.required, r.es.required)
    for (const [k, v] of Object.entries({ '12b': es.lines.line12b, '12c': es.lines.line12c, '14a': es.lines.line14a }))
      if (Math.abs(v - r.es[k]) > 0.005) fail(r.id, `1040-ES line ${k}`, v, r.es[k])
    if (r.es.required) { esRequired++; if (Math.abs(es.quarterly - r.es.quarter) > 0.005) fail(r.id, '1040-ES quarter', es.quarterly, r.es.quarter) }
  }
}
console.log(`Layer 16 (${YEAR}): ${N} payment histories, ${owing} owe a penalty, ${esRequired} need estimates next year; ${fails} disagreements with the form-layout reference.`)
if (fails) process.exit(1)
