// Check 4 for the self-employment layer: random households with one to three Schedule C businesses (one or
// both spouses), 1099-NECs, and sometimes W-2 wages, graph vs. tests/reference_se.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS, NO_QBI } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261214; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.4) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const EXP = ['advertising', 'contractLabor', 'depreciation', 'insurance', 'legal', 'office', 'rentOther', 'repairs', 'supplies', 'taxesLicenses', 'travel', 'utilities', 'wages', 'otherExpenses']
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfj', 'mfs', 'hoh'])
  const mfj = filingStatus === 'mfj'
  const businesses = Array.from({ length: pick([1, 1, 2, 3]) }, () => {
    const scale = pick([600, 5000, 40000, 150000, 400000])
    const b = { name: 'B', forProfit: true, specialCases: false, grossReceipts: amt(scale) }
    if (mfj) b.isSpouse = rnd() < 0.4
    if (rnd() < 0.2) b.returns = amt(b.grossReceipts / 20)
    if (rnd() < 0.2) b.costOfGoodsSold = amt(b.grossReceipts / 2)
    if (rnd() < 0.1) b.otherIncome = amt(scale / 20)
    for (const k of EXP) if (rnd() < 0.2) b[k] = amt(scale / 16)
    if (rnd() < 0.4) { b.milesJanJun = Math.floor(rnd() * 8000); b.milesJulDec = Math.floor(rnd() * 8000); if (rnd() < 0.5) b.parkingTolls = amt(400) }
    else if (rnd() < 0.3) b.carActual = amt(9000)
    if (rnd() < 0.4) b.mealsPaid = amt(4000)
    if (rnd() < 0.3) b.homeOfficeSqFt = pick([100, 250, 300, 450, Math.floor(rnd() * 600)])
    return b
  })
  const nec = []
  for (const b of businesses) if (rnd() < 0.5) nec.push({ payer: 'C', box1a: Math.min(b.grossReceipts, amt(b.grossReceipts + 1)), box4: rnd() < 0.1 ? amt(2000) : 0, selfEmploymentIncome: true, ...(mfj ? { isSpouse: b.isSpouse } : {}) })
  const h = { id, filingStatus, businesses, nec }
  if (rnd() < 0.5) h.w2s = Array.from({ length: pick([1, 2]) }, () => { const x = pick([amt(60000), amt(180000), amt(260000)]); return { employer: 'E', box1: x, box3: Math.min(x, Y25 ? 176100 : 184500), box5: x, ...(rnd() < 0.1 ? { box7: amt(5000) } : {}), ...(mfj ? { isSpouse: rnd() < 0.5 } : {}) } })
  cases.push(h)
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_se.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const IGNORE = ['/stopsBusinessLossLimited', '/stopsExcessBusinessLoss']
const bad = []
let under400 = 0, capped = 0, amt09 = 0, loss = 0, couples = 0, skipped = 0
for (const c of cases) {
  const want = ref[c.id]
  // losses: answer the loss questions yes so the loss passes through
  const businesses = c.businesses.map(b => ({ ...b, materiallyParticipated: true, allAtRisk: true }))
  const answers = { ...NO_FAMILY_CREDITS, ...NO_QBI, hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasOtherIncomeOrAdjustments: false, youBornBefore1962: false, spouseBornBefore1962: false,
    // 2025: W-2 box 7 tips feed Schedule 1-A, which asks about them; the SE lines checked here sit above it
    ...(Y25 && c.filingStatus !== 'mfs' && (c.w2s || []).some(w => w.box7 > 0) ? { tipsQualify: true, schedule1AValidSsn: true } : {}) }
  const out = evaluate({ filingStatus: c.filingStatus, businesses, nec: c.nec, w2s: c.w2s, answers,
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0, ...(c.filingStatus === 'mfs' ? { spouseItemizes: false } : {}) } })
  if (out.stops.some(s => s.fact === '/stopsExcessBusinessLoss')) { skipped++; continue }
  const L = f => out.lines.find(l => l.fact === f).value
  const got = { s1_3: L('/schedule1Line3'), s1_15: L('/schedule1Line15'), s2_4: L('/schedule2Line4'), s2_11: L('/schedule2Line11'), l9: L('/form1040Line9'), l10: L('/form1040Line10'), agi: L('/form1040Line11a'), l25b: L('/form1040Line25b'),
    se12You: out.scheduleSE?.you.line12 ?? 0, se12Spouse: out.scheduleSE?.spouse.line12 ?? 0, se13You: out.scheduleSE?.you.line13 ?? 0, se13Spouse: out.scheduleSE?.spouse.line13 ?? 0 }
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  const l31 = out.scheduleC.map(b => b.line31); if (JSON.stringify(l31) !== JSON.stringify(want.l31)) diff.push(`l31 ${l31} vs ${want.l31}`)
  const stops = out.stops.map(s => s.fact).filter(s => !IGNORE.includes(s))
  if (diff.length || out.questions.length || stops.length) bad.push(`#${c.id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.where + '.' + q.answerKey)} stops=${stops}`)
  const se = out.scheduleSE
  if (se && [se.you, se.spouse].some(p => p.line2 > 0 && p.line6 === 0)) under400++
  if (se && [se.you, se.spouse].some(p => p.line6 > p.line9)) capped++
  if (want.s2_11 > 0) amt09++
  if (want.l31.some(x => x < 0)) loss++
  if (c.filingStatus === 'mfj' && c.businesses.some(b => b.isSpouse) && c.businesses.some(b => !b.isSpouse)) couples++
}
console.log(`  exercised: under $400 ${under400}, past the wage base ${capped}, 0.9% on SE income ${amt09}, a business loss ${loss}, both spouses in business ${couples}, skipped (Form 461) ${skipped}`)
console.log(`Random self-employment cross-check (${YEAR}): ${N - skipped - bad.length} of ${N - skipped} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
