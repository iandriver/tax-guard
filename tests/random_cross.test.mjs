// Check 4 (lite): random households, graph vs. tests/reference_tax.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25 } from './year.mjs'
const N = Number(process.argv[2] || 3000)
let seed = 20261209; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const cases = []
for (let id = 0; id < N; id++) {
  const st = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const scale = pick([20000, 80000, 200000, 600000, 1500000])
  const ti = Math.floor(rnd() * scale)
  const qd = rnd() < 0.7 ? Math.floor(rnd() * Math.min(ti, scale / 3)) : 0
  const cgd = rnd() < 0.5 ? Math.floor(rnd() * Math.max(0, Math.min(ti - qd, scale / 5))) : 0
  cases.push({ id, st, ti, qd, cgd })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_tax.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r.tax]))
let bad = []
for (const c of cases) {
  const out = evaluate({ filingStatus: c.st,
    dividends: (c.qd || c.cgd) ? [{ payer: 'x', box1a: c.qd, box1b: c.qd, box2a: c.cgd, holdingPeriodMet: true }] : [],
    answers: { hasForeignAccountOrTrust: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOutOfScopeInterestItems: false, taxableIncome: c.ti } })
  const tax = out.lines.find(l => l.fact === '/form1040Line16').value
  if (tax !== ref[c.id]) bad.push(`${JSON.stringify(c)} graph ${tax} reference ${ref[c.id]}`)
}
console.log(`Random cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
