// Check 4 for the W-2 layer: random households with one to four W-2s, graph vs. tests/reference_wages.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS, NO_QBI } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261210; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.4) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const w2s = Array.from({ length: pick([1, 1, 2, 2, 3, 4]) }, () => {
    const box5 = pick([amt(80000), amt(200000), 150000 + amt(250000), amt(700000)])
    const box1 = Math.max(0, Math.round((box5 - amt(30000)) * 100) / 100)
    const box3 = Math.min(box5, Y25 ? 176100 : 184500)
    // employers usually withhold 6.2% exactly; sometimes too much
    const box4 = rnd() < 0.08 ? Math.round(box3 * 0.07 * 100) / 100 : Math.round(box3 * 0.062 * 100) / 100
    const box6 = Math.round((box5 * 0.0145 + (box5 > 200000 && rnd() < 0.8 ? (box5 - 200000) * 0.009 : 0)) * 100) / 100
    const w = { employer: 'E', box1, box2: amt(box1 * 0.25), box3, box4, box5, box6 }
    if (filingStatus === 'mfj') w.isSpouse = rnd() < 0.5
    if (rnd() < 0.3) w.box12 = { D: amt(12000, false) }
    return w
  })
  const interest = rnd() < 0.4 ? [{ payer: 'Bank', box1: amt(3000) }] : []
  // Wages and interest are never QBI: since layer 13 line 13b is figured (0 here) and a typed amount is ignored
  const typedQbi = rnd() < 0.2 ? amt(8000, false) : 0, lines13 = 0
  cases.push({ id, filingStatus, w2s, interest, lines13, typedQbi })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_wages.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
for (const c of cases) {
  const out = evaluate({ filingStatus: c.filingStatus, w2s: c.w2s, interest: c.interest,
    answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
      hasOtherIncomeOrAdjustments: false, deferralsOverLimitAreCatchUp: true, youBornBefore1962: false, spouseBornBefore1962: false, schedule1AValidSsn: false, ...NO_FAMILY_CREDITS, ...NO_QBI },
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: c.typedQbi, ...(c.filingStatus === 'mfs' ? { spouseItemizes: false } : {}) } })
  const L = f => out.lines.find(l => l.fact === f).value
  const got = { l1a: L('/form1040Line1a'), l25a: L('/form1040Line25a'), s3_11: L('/schedule3Line11'), s2_17b: L(Y25 ? '/schedule2Line11' : '/schedule2Line17b'), l25c: L('/form1040Line25c'),
    agi: L('/adjustedGrossIncome'), l15: L('/form1040Line15'), l16: L('/form1040Line16') }
  const want = ref[c.id]
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  if (diff.length || out.questions.length || out.stops.length)
    bad.push(`#${c.id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.answerKey)} stops=${out.stops.map(s => s.fact)}`)
}
const nz = k => Object.values(ref).filter(r => r[k] > 0).length
console.log(`  exercised: excess social security ${nz("s3_11")}, Additional Medicare Tax ${nz("s2_17b")}, Medicare withholding refund/credit ${nz("l25c")}, taxable income > 0 ${nz("l15")}`)
console.log(`Random W-2 cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
