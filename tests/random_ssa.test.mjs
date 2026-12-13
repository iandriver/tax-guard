// Check 4 for the Social Security layer: random households with one to three SSA-1099/RRB-1099 forms
// plus wages, pensions, interest and (sometimes) other income, graph vs. tests/reference_ssa.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS, NO_QBI } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261210; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.4) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const socialSecurity = Array.from({ length: pick([1, 1, 2, 3]) }, () => {
    const form = pick(['ssa', 'ssa', 'rrb'])
    const box3 = pick([amt(12000), amt(30000), amt(50000)])
    const box4 = rnd() < 0.1 ? amt(box3 * 1.3) : 0
    const s = { form, box3, box4 }
    if (rnd() < 0.7) s.box5 = Math.round((box3 - box4) * 100) / 100
    if (rnd() < 0.4) s[form === 'ssa' ? 'box6' : 'box10'] = amt(box3 * 0.1)
    return s
  })
  const h = { id, filingStatus, socialSecurity, hasOther: rnd() < 0.25, livedApart: filingStatus === 'mfs' ? rnd() < 0.5 : undefined }
  const scale = pick([10000, 30000, 60000, 150000])
  if (rnd() < 0.6) h.w2s = Array.from({ length: pick([1, 2]) }, () => ({ employer: 'E', box1: amt(scale), ...(filingStatus === 'mfj' ? { isSpouse: rnd() < 0.5 } : {}) }))
  if (rnd() < 0.5) { const x = amt(scale); h.retirement = [{ payer: 'P', box1: x, box2a: x, codes: '7', rolledOver: 0 }] }
  if (rnd() < 0.5) h.interest = [{ payer: 'B', box1: amt(scale / 10), ...(rnd() < 0.4 ? { box8: amt(scale / 3) } : {}) }]
  if (h.hasOther) { h.line8 = pick([0, amt(scale), amt(scale / 5)]); h.adjustments = pick([0, amt(scale / 5)]) }
  cases.push(h)
  if (process.env.SHOW == id) console.log(JSON.stringify(h))
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_ssa.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
let partial = 0, full85 = 0, mfsTogether = 0
for (const c of cases) {
  const want = ref[c.id]
  const answers = { ...NO_FAMILY_CREDITS, ...NO_QBI, hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasOtherIncomeOrAdjustments: c.hasOther, ssWorksheetExceptions: false, ssLumpSumForEarlierYear: false, youBornBefore1962: false, spouseBornBefore1962: false, schedule1AOtherItems: false,
    ...(c.filingStatus === 'mfs' ? { ssLivedApartAllYear: c.livedApart } : {}),
    ...(c.hasOther ? { form1040Line8: c.line8, ssOtherAdjustments: c.adjustments } : {}) }
  const out = evaluate({ filingStatus: c.filingStatus, socialSecurity: c.socialSecurity, w2s: c.w2s, retirement: c.retirement, interest: c.interest, answers,
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0,
      ...(c.filingStatus === 'mfs' ? { spouseItemizes: false } : {}), ...(c.hasOther ? { adjustedGrossIncome: want.agi } : {}) } })
  const L = f => out.lines.find(l => l.fact === f).value
  const got = { l6a: L('/form1040Line6a'), l6b: L('/form1040Line6b'), l6d: L('/form1040Line6d'), l9: L('/form1040Line9'), agi: L('/adjustedGrossIncome'), l25b: L('/form1040Line25b') }
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  const stops = out.stops.map(s => s.fact).filter(s => s !== '/stopsSsRepaymentOver3000')
  if (diff.length || out.questions.length || stops.length)
    bad.push(`#${c.id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.where + '.' + q.answerKey)} stops=${stops}`)
  if (want.l6b > 0 && want.l6b < Math.round(want.l6a * 0.85)) partial++
  if (want.l6b > 0 && want.l6b === Math.round(want.l6a * 0.85)) full85++
  if (c.filingStatus === 'mfs' && !c.livedApart && want.l6b > 0) mfsTogether++
}
console.log(`  exercised: partly taxable ${partial}, capped at 85% ${full85}, separate filers who lived together ${mfsTogether}, with other income ${cases.filter(c => c.hasOther).length}`)
console.log(`Random Social Security cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
