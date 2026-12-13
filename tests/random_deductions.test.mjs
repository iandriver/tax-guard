// Check 4 for layer 3: random households with deductions, graph vs. tests/reference_sched_a.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS, NO_QBI } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261211; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.3) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const agi = pick([amt(60000), 95000 + amt(20000), 45000 + amt(15000), amt(400000), 230000 + amt(600000), amt(2000000)])
  const d = { adjustedGrossIncome: agi, canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, hasExcludedForeignIncome: false,
    agedBlindBoxes: pick([0, 0, 0, 1, 2]) }
  if (filingStatus === 'mfs') d.spouseItemizes = rnd() < 0.4
  if (!['mfj', 'qss', 'mfs'].includes(filingStatus) && d.agedBlindBoxes > 2) d.agedBlindBoxes = 2
  if (rnd() < 0.5) d.medicalExpenses = amt(agi * 0.2 + 1000)
  if (rnd() < 0.9) d.stateLocalIncomeOrSalesTax = amt(agi * 0.08 + 500)
  if (rnd() < 0.7) d.realEstateTax = amt(20000)
  if (rnd() < 0.2) d.personalPropertyTax = amt(2000)
  if (rnd() < 0.6) { d.cashGifts = amt(agi * 0.2); if (!Y25) d.cashGiftsEligibleForLine12f = amt(d.cashGifts) }
  if (rnd() < 0.2) { d.noncashGifts = amt(agi * 0.09); d.giftsOfAppreciatedProperty = false }
  if (rnd() < 0.1) d.mortgageInterestNotOn1098 = amt(5000)
  d.form1040Line13b = rnd() < 0.3 ? amt(50000) : 0
  const mortgages = rnd() < 0.6 ? Array.from({ length: pick([1, 1, 2]) }, () => ({ box1: amt(25000), box2: amt(filingStatus === 'mfs' ? 180000 : 360000), ...(rnd() < 0.3 ? { box5: amt(3000) } : {}), ...(rnd() < 0.2 ? { box6: amt(4000) } : {}) })) : []
  if (mortgages.length || d.mortgageInterestNotOn1098) d.mortgageSpecialSituations = false
  const gambling = rnd() < 0.3 ? { winnings: amt(pick([3000, 30000, 200000])), losses: amt(pick([3000, 30000, 200000])) } : undefined
  cases.push({ id, filingStatus, deductions: d, mortgages, ...(gambling ? { gambling } : {}) })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_sched_a.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
for (const c of cases) {
  const { id, ...input } = c
  const out = evaluate({ ...input, answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOtherIncomeOrAdjustments: true, youBornBefore1962: false, spouseBornBefore1962: false, schedule1AOtherItems: false, ...NO_FAMILY_CREDITS, ...NO_QBI } })
  const d = out.deductions, line = f => out.lines.find(l => l.fact === f).value
  const got = { std: d.standardDeduction, l4: d.scheduleA['4'], l5e: d.scheduleA['5e'], l8d: Y25 ? 0 : d.scheduleA['8d'], l15: d.scheduleA[Y25 ? '14' : '15'], lgam: out.fact('/scheduleAGamblingLosses'), l18: d.itemizedDeductions,
    itemizes: d.itemizes, l12e: line('/form1040Line12e'), l12f: Y25 ? 0 : line('/form1040Line12f') }
  const want = ref[id]
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  if (diff.length || out.questions.length || out.stops.length) bad.push(`#${id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.answerKey)} stops=${out.stops.map(s => s.fact)}`)
}
console.log(`Random deductions cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
