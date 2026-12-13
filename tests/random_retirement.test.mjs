// Check 4 for the 1099-R layer: random households with one to four 1099-Rs, graph vs. tests/reference_retirement.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25 } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261212; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.4) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const retirement = Array.from({ length: pick([1, 1, 2, 3, 4]) }, () => {
    const kind = pick(['ira', 'ira', 'pension', 'pension', 'rollover', 'roth'])
    const box1 = pick([amt(20000), amt(80000), amt(250000)])
    const r = { payer: 'P', box1, box4: amt(box1 * 0.2) }
    if (kind === 'ira') {
      Object.assign(r, { ira: true, codes: pick(['7', '7', '1', '2', '4']) })
      if (rnd() < 0.5) r.box2a = box1; else r.box2bNotDetermined = true
      r.rolledOver = rnd() < 0.2 ? amt(box1) : 0
      if (['7'].includes(r.codes)) r.qcd = rnd() < 0.3 ? Math.min(amt(box1 - r.rolledOver), 50000) : 0
    } else if (kind === 'pension') {
      Object.assign(r, { codes: pick(['7', '7', '1', '2', '3', '4', '7B']), box2a: rnd() < 0.3 ? Math.max(0, Math.round((box1 - amt(box1 / 4)) * 100) / 100) : box1 })
      r.rolledOver = rnd() < 0.15 ? amt(r.box2a) : 0
    } else if (kind === 'rollover') Object.assign(r, { codes: 'G', box2a: 0, box4: 0 })
    else Object.assign(r, { codes: 'Q', box4: 0 })
    if (r.codes.includes('1')) r.earlyExceptionClaimed = false
    return r
  })
  cases.push({ id, filingStatus, retirement })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_retirement.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
for (const c of cases) {
  const out = evaluate({ filingStatus: c.filingStatus, retirement: c.retirement,
    answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
      hasOtherIncomeOrAdjustments: false, iraBasisOrConversion: false, youBornBefore1962: false, spouseBornBefore1962: false },
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0, ...(c.filingStatus === 'mfs' ? { spouseItemizes: false } : {}) } })
  const L = f => out.lines.find(l => l.fact === f).value
  const got = { l4a: L('/form1040Line4a'), l4b: L('/form1040Line4b'), l5a: L('/form1040Line5a'), l5b: L('/form1040Line5b'), s2_5: L('/schedule2Line5'),
    l25b: L('/form1040Line25b'), agi: L('/adjustedGrossIncome'), l16: L('/form1040Line16') }
  const want = ref[c.id]
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  if (diff.length || out.questions.length || out.stops.length)
    bad.push(`#${c.id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.where + '.' + q.answerKey)} stops=${out.stops.map(s => s.fact)}`)
}
const nz = k => Object.values(ref).filter(r => r[k] > 0).length
console.log(`  exercised: line 4a ${nz('l4a')}, line 5a ${nz('l5a')}, 10% additional tax ${nz('s2_5')}`)
console.log(`Random 1099-R cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
