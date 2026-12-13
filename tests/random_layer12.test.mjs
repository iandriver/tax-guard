// Check 4 for layer 12: random households with W-2s (some with code W), HSAs, 1099-SAs, 1099-Ks and 1099-MISCs,
// graph vs. tests/reference_layer12.py, which works Form 8889 from the form text (Line 3 rules and worksheet,
// line 6 split, line 7 catch-up) and sorts the 1099-K and 1099-MISC amounts from the recipient instructions.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, NO_FAMILY_CREDITS } from './year.mjs'
const N = Number(process.argv[2] || 1500)
let seed = 20261212; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = max => Math.floor(rnd() * max)
const cents = max => Math.round(rnd() * max * 100) / 100
const yes = p => rnd() < p
const cases = []
for (let id = 0; id < N; id++) {
  const dump = process.env.DUMP == id
  const filingStatus = pick(['single', 'single', 'mfj', 'mfj', 'hoh', 'mfs'])
  const mfj = filingStatus === 'mfj', married = mfj || filingStatus === 'mfs'
  const people = mfj ? ['you', 'spouse'] : ['you']
  const w2W = { you: 0, spouse: 0 }
  const w2s = people.map(p => {
    const wages = 20000 + amt(150000)
    const w = { employer: 'E', box1: wages, box3: Math.min(wages, 176100), box5: wages }
    if (mfj) w.isSpouse = p === 'spouse'
    if (yes(0.4)) { w2W[p] = pick([500, 1000, amt(3000), cents(2000)]); w.box12 = { W: w2W[p] } }
    return w
  })
  const hsa = [], sa1099 = []
  for (const p of people) {
    const dist = yes(0.35)
    if (!(w2W[p] > 0 || yes(0.5) || dist)) continue
    const h = { testingPeriodFailure: false }
    if (mfj) h.isSpouse = p === 'spouse'
    const kind = pick(['self', 'family', 'mixed', 'partial', 'partial', 'none'])
    let mS = 0, mF = 0
    if (kind === 'self') mS = 12; else if (kind === 'family') mF = 12
    else if (kind === 'mixed') { mS = 1 + amt(11); mF = 12 - mS } else if (kind === 'partial') { mS = amt(6); mF = amt(12 - mS) }
    h.monthsSelfOnly = mS; h.monthsFamily = mF
    h.age55OrOlder = yes(0.3)
    if (married && h.age55OrOlder && mS > 0 && mF > 0) h.age55OrOlder = false   // a stop (tested by hand)
    if (mS + mF > 0 && mS + mF < 12) h.eligibleOnDecember1 = yes(0.5)
    if (mS > 0 && mF > 0) h.familyOnDecember1 = yes(0.5)
    if (h.eligibleOnDecember1) h.useLastMonthRule = yes(0.5)
    if (married && mF > 0) { h.spouseHasSeparateHsa = mF === 12 && yes(0.4); if (h.spouseHasSeparateHsa && yes(0.3)) h.familyLimitShare = amt(5000) }
    if (yes(0.75)) h.contributions = pick([amt(9000), cents(4000), 1000, 3000])
    h.excessWithdrawn = true
    if (w2W[p] > 0) h.employerTimingIssue = false
    if (dist) {
      const n = 1 + amt(2)
      for (let j = 0; j < n; j++) {
        const code = pick(['1', '1', '1', '2', '3'])
        const s = { payer: 'T', box1: code === '2' ? cents(800) : cents(6000), code }
        if (code === '2') s.box2 = Math.min(s.box1, cents(60))
        if (mfj) s.isSpouse = p === 'spouse'
        sa1099.push(s)
      }
      h.qualifiedMedicalExpenses = pick([0, amt(5000), cents(3000)])
      h.exceptedAmount = pick([0, 0, amt(3000)])
      if (yes(0.15)) h.rolledOver = amt(500)
    }
    hsa.push(h)
  }
  const k1099 = yes(0.3) ? Array.from({ length: 1 + amt(2) }, () => {
    const a = amt(4000), b = amt(3000)
    const k = { filer: 'App', box1a: a + b, allBusiness: false, errorPart: a, personalLossPart: b }
    if (yes(0.2)) k.box4 = amt(300)
    if (mfj) k.isSpouse = yes(0.5)
    return k
  }).filter(k => k.box1a > 0) : []
  const misc = yes(0.3) ? Array.from({ length: 1 + amt(2) }, () => {
    const m = { payer: 'P', box3: cents(5000), box3Business: false, box3PrizeOrAward: yes(0.5) }
    if (yes(0.3)) m.box8 = cents(800)
    if (yes(0.3)) m.box4 = amt(500)
    if (mfj) m.isSpouse = yes(0.5)
    return m
  }) : []
  if (dump) console.log(JSON.stringify({ filingStatus, hsa, w2W }))
  cases.push({ id, filingStatus, w2s, w2W, wages: w2s.reduce((t, w) => t + w.box1, 0), hsa, sa1099, k1099, misc })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_layer12.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n'), env: { ...process.env, TAX_YEAR: String(YEAR) } })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
let withExcess = 0, withTax = 0, withSplit = 0
for (const c of cases) {
  const out = evaluate({ filingStatus: c.filingStatus, w2s: c.w2s, hsa: c.hsa, sa1099: c.sa1099, k1099: c.k1099, misc: c.misc,
    answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOtherIncomeOrAdjustments: false,
      deferralsOverLimitAreCatchUp: true, youBornBefore1962: false, spouseBornBefore1962: false, schedule1AValidSsn: false, ...NO_FAMILY_CREDITS },
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0, ...(c.filingStatus === 'mfs' ? { spouseItemizes: false } : {}) } })
  const want = ref[c.id]
  const L = f => out.lines.find(l => l.fact === f)?.value
  const got = { s8f: L('/schedule1Line8f'), s8i: L('/schedule1Line8i'), s8z: L('/schedule1Line8z'), s13: L('/schedule1Line13'), s13c: L('/schedule2Line13c'),
    entry: L('/schedule1Form1099KEntry'), agi: L('/form1040Line11a') }
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  ;(out.form8889 || []).forEach((h, i) => { for (const [k, v] of Object.entries(want.hsa[i])) if (h[k] !== v) diff.push(`hsa${i}.${k}: graph ${h[k]} ref ${v}`) })
  const gotStops = out.stops.map(s => s.fact).sort()
  if (JSON.stringify(gotStops) !== JSON.stringify(want.stops)) diff.push(`stops graph ${gotStops} ref ${want.stops}`)
  if (!want.stops.length && out.questions.length) diff.push(`questions ${out.questions.map(q => q.where + '.' + q.answerKey)}`)
  if (diff.length) bad.push(`#${c.id} ${diff.map(k => typeof k === 'string' && k in got ? `${k}: graph ${got[k]} ref ${want[k]}` : k).join('; ')}`)
  withExcess += want.hsa.some(h => h.line13 < (c.hsa.find(() => true)?.contributions ?? 0)); withTax += want.s13c > 0; withSplit += c.hsa.some(h => h.spouseHasSeparateHsa)
}
console.log(`  exercised: HSA additional tax ${withTax}, family limit split ${withSplit}, 1099-K entry ${cases.filter(c => ref[c.id].entry > 0).length}, prizes ${cases.filter(c => ref[c.id].s8i > 0).length}`)
console.log(`Random 1099-K / 1099-MISC / HSA cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
