// Check 4 for Schedule 1-A: random households with tips and overtime on W-2s, new-vehicle loans and
// filers born before 1962, MAGI from $0 to $600,000, graph vs. tests/reference_sch1a.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS, NO_QBI } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261211; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.4) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfj', 'mfs', 'hoh', 'qss'])
  // MAGI clustered around each threshold so the step rounding is exercised
  const agi = pick([amt(600000), 75000 + amt(120000), 100000 + amt(60000), 150000 + amt(260000), 200000 + amt(60000), 300000 + amt(260000),
    pick([101000, 151999, 300999, 200001, 100000.5, 150000.01])])
  const w2s = Array.from({ length: pick([0, 1, 1, 2]) }, () => {
    const who = filingStatus === 'mfj' ? { isSpouse: rnd() < 0.5 } : {}
    if (Y25) {   // 2025: tips in box 7 (sometimes the filer's own record differs), overtime typed from pay records
      const w = { employer: 'E', box1: amt(150000), box5: amt(150000), ...who }
      if (rnd() < 0.5) { w.box7 = pick([amt(8000), amt(30000)]); if (rnd() < 0.3) w.qualifiedTips = amt(w.box7 + 1) }
      if (rnd() < 0.5) w.qualifiedOvertime = pick([amt(6000), amt(20000)])
      return w
    }
    const box12 = []
    if (rnd() < 0.5) box12.push({ code: 'TP', amount: pick([amt(8000), amt(30000)]) })
    if (rnd() < 0.5) box12.push({ code: 'TT', amount: pick([amt(6000), amt(20000)]) })
    return { employer: 'E', box1: amt(150000), box12, ...who }
  })
  const vehicleLoans = Array.from({ length: pick([0, 0, 1, 2]) }, () => ({ lender: 'L', interest: pick([amt(3000), amt(14000)]),
    ...(rnd() < 0.2 ? { deductedElsewhere: amt(2000) } : {}), newVehicle: rnd() < 0.85, assembledInUs: rnd() < 0.8, loanQualifies: rnd() < 0.9 }))
  cases.push({ id, filingStatus, agi, w2s, vehicleLoans, you65: rnd() < 0.4, spouse65: rnd() < 0.4, validSsn: rnd() < 0.9 })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_sch1a.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
let phased = 0, carCut = 0, seniorCut = 0
for (const c of cases) {
  const mfj = c.filingStatus === 'mfj', mfs = c.filingStatus === 'mfs'
  const tipsOf = w => Y25 ? (w.qualifiedTips ?? w.box7 ?? 0) : (w.box12.find(x => x.code === 'TP')?.amount ?? 0)
  const hasTipsOt = c.w2s.some(w => Y25 ? (w.box7 !== undefined || w.qualifiedOvertime !== undefined || w.qualifiedTips !== undefined) : w.box12.length)
  const out = evaluate({ filingStatus: c.filingStatus, w2s: c.w2s, vehicleLoans: c.vehicleLoans,
    answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
      hasOtherIncomeOrAdjustments: true, schedule1AOtherItems: false, deferralsOverLimitAreCatchUp: true, ...NO_FAMILY_CREDITS, ...NO_QBI, youBornBefore1962: c.you65,
      ...(mfj ? { spouseBornBefore1962: c.spouse65 } : {}), ...(!mfs && (hasTipsOt || c.you65 || (mfj && c.spouse65)) ? { schedule1AValidSsn: c.validSsn } : {}),
      ...(!mfs && c.w2s.some(w => tipsOf(w) > 0) ? { tipsQualify: true } : {}) },
    deductions: { adjustedGrossIncome: c.agi, canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0, ...(mfs ? { spouseItemizes: false } : {}) } })
  const L = f => out.lines.find(l => l.fact === f).value
  const got = { l15: L('/schedule1ALine15'), l27: L('/schedule1ALine27'), l36: L('/schedule1ALine36'), l43: L('/schedule1ALine43'), l13a: L('/form1040Line13a') }
  const want = ref[c.id]
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  if (diff.length || out.questions.length || out.stops.length)
    bad.push(`#${c.id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.where + '.' + q.answerKey)} stops=${out.stops.map(s => s.fact)}`)
  const thr = mfj ? 300000 : 150000
  if (c.agi > thr && (want.l15 > 0 || want.l27 > 0)) phased++
  if (c.agi > (mfj ? 200000 : 100000) && want.l36 > 0) carCut++
  if (c.agi > (mfj ? 150000 : 75000) && want.l43 > 0) seniorCut++
}
console.log(`  exercised: tips/overtime phased down ${phased}, car interest phased down ${carCut}, senior amount phased down ${seniorCut}`)
console.log(`Random Schedule 1-A cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
