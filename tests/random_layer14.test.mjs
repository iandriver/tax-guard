// Check 4 for layer 14: random households, graph vs. tests/reference_layer14.py (Form 8960 and Form 6251,
// typed from the form text). The reference gets the upstream lines (AGI, line 14, line 16, ...) from the
// graph's own output, which the other random tests check; it figures Forms 8960 and 6251 itself.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261214; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.3) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const scale = pick([80000, 250000, 600000, 1500000])
  const joint = filingStatus === 'mfj'
  const w2s = [{ employer: 'A', box1: amt(scale, false), isSpouse: false }]
  const interest = rnd() < 0.7 ? [{ payer: 'Bank', box1: amt(scale / 5), ...(rnd() < 0.3 ? { box8: 20000, box9: amt(20000, false) } : {}) }] : []
  const dividends = rnd() < 0.7 ? [(() => { const a = amt(scale / 4, false); const q = rnd() < 0.7 ? Math.floor(a * rnd()) : 0
    return { payer: 'Fund', box1a: a, box1b: q, box2a: rnd() < 0.5 ? amt(scale / 10, false) : 0, holdingPeriodMet: true, ...(rnd() < 0.2 ? { box7: amt(joint ? 600 : 300, false) } : {}) } })()] : []
  const sales = rnd() < 0.35 ? Array.from({ length: 1 + Math.floor(rnd() * 3) }, () => {
    const p = amt(scale / 2, false); return { form: '1099b', term: pick(['short', 'long']), proceeds: p, basis: amt(p * 1.3, false), basisReportedToIrs: true } }) : []
  const iso = rnd() < 0.5 ? Array.from({ length: 1 + Math.floor(rnd() * 3) }, () => {
    const price = amt(60); return { shares: 1 + Math.floor(rnd() * 4000), exercisePrice: price, fmvAtExercise: Math.round((price + amt(250)) * 100) / 100, soldSameYear: rnd() < 0.2, vestedAtExercise: true } }) : []
  const deductions = { canBeClaimedAsDependent: false, hasExcludedForeignIncome: false, hasOtherItemizedDeductions: false, mortgageSpecialSituations: false, giftsOfAppreciatedProperty: false,
    ...(rnd() < 0.7 ? { stateLocalIncomeOrSalesTax: amt(scale / 12, false), realEstateTax: amt(20000, false) } : {}),
    ...(rnd() < 0.4 ? { cashGifts: amt(scale / 20, false) } : {}), ...(filingStatus === 'mfs' ? { spouseItemizes: false } : {}) }
  const mortgages = rnd() < 0.3 ? [{ lender: 'L', box1: amt(40000, false), box2: 300000 }] : []
  const senior = rnd() < 0.2
  const answers = { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasUnreportedWashSale: false, anyEmployerStockSales: false, hasOtherIncomeOrAdjustments: false, youBornBefore1962: senior, spouseBornBefore1962: false,
    schedule1AValidSsn: true, foreignTaxOtherConditionsConfirmed: true, niitOtherItems: false, amtOtherItems: false }
  Object.assign(answers, NO_FAMILY_CREDITS)
  if (!Y25) deductions.cashGiftsEligibleForLine12f = 0
  if (senior) deductions.agedBlindBoxes = 1
  cases.push({ id, filingStatus, w2s, interest, dividends, sales, iso, deductions, mortgages, answers })
}
const ST = { single: 'single', mfj: 'mfj', mfs: 'mfs', hoh: 'hoh', qss: 'qss' }
const rows = [], outs = {}
let skipped = 0, stops = {}
for (const c of cases) {
  const { id, ...input } = c
  const out = evaluate(input)
  const L = Object.fromEntries(out.lines.map(l => [l.fact, l.value]))
  if (out.stops.length) { skipped++; for (const s of out.stops) stops[s.fact] = (stops[s.fact] || 0) + 1; continue }
  if (out.questions.length) { console.log(`#${id} q=${out.questions.map(q => q.answerKey).join(',')}`); skipped++; continue }
  outs[id] = out
  const sd = out.scheduleD ? Object.fromEntries(out.scheduleD.map(r => [r.line, r.h])) : null
  const A = out.deductions?.scheduleA || {}
  rows.push({ id, year: YEAR, filing_status: ST[c.filingStatus], agi: L['/adjustedGrossIncome'], line14: L['/form1040Line14'], senior_deduction: L['/schedule1ALine43'] || 0,
    itemizes: out.deductions.itemizes, schA_line7: A['7'] || 0, line12e: L['/form1040Line12e'], pab_interest: c.interest.reduce((s, i) => s + (i.box9 || 0), 0),
    iso_lots: c.iso.map(l => ({ shares: l.shares, price_paid_per_share: l.exercisePrice, fmv_per_share: l.fmvAtExercise, sold_same_year: l.soldSameYear })),
    taxable_interest: L['/form1040Line2b'], ordinary_dividends: L['/form1040Line3b'], qualified_dividends: L['/form1040Line3a'], line7a: L['/form1040Line7a'],
    ...(sd ? { schD_line15: sd['15'], schD_line16: sd['16'] } : {}), regular_tax: L['/form1040Line16'], foreign_tax_credit: L['/schedule3Line1'] })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_layer14.py', import.meta.url).pathname], { input: rows.map(r => JSON.stringify(r)).join('\n'), maxBuffer: 64 << 20 })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
const seen = { niit: 0, amt: 0, partIII: 0, iso: 0, mfsAdd: 0, phaseout: 0, amtftc: 0, senior: 0 }
if (process.env.SHOW) console.log(JSON.stringify(cases[Number(process.env.SHOW)].iso))
for (const r of rows) {
  const out = outs[r.id], R = ref[r.id], diffs = []
  for (const l of ['8', '12', '13', '14', '15', '16', '17']) if ((out.form8960?.[l] ?? 0) !== (r.agi > 0 && out.form8960 ? R.f8960[l] : (out.form8960 ? R.f8960[l] : out.form8960?.[l] ?? 0))) diffs.push(`8960/${l} ${out.form8960?.[l]} vs ${R.f8960[l]}`)
  const L = Object.fromEntries(out.lines.map(l => [l.fact, l.value]))
  const want6251 = R.f6251
  for (const l of ['1a', '1b', '2a', '2g', '2i', '4', '5', '6', '7', '9', '10', '11']) if (L[`/form6251Line${l}`] !== undefined && L[`/form6251Line${l}`] !== want6251[l]) diffs.push(`6251/${l} ${L[`/form6251Line${l}`]} vs ${want6251[l]}`)
  if (out.form6251) for (const l of ['8', '40', '18', '31', '34']) { const g = l === '8' ? out.form6251.lines['8'] : out.form6251.partIIILines?.[l]; if (g !== undefined && g !== null && g !== want6251[l]) diffs.push(`6251/${l} ${g} vs ${want6251[l]}`) }
  const niit = out.form8960 ? out.form8960['17'] : 0
  if (L['/schedule2Line6'] !== niit) diffs.push(`sch2 line6 ${L['/schedule2Line6']} vs ${niit}`)
  if (L['/form1040Line17'] !== want6251['11']) diffs.push(`1040 line17 ${L['/form1040Line17']} vs ${want6251['11']}`)
  if (diffs.length) bad.push(`#${r.id} ${r.filing_status} ${diffs.join('; ')}`)
  if (niit > 0) seen.niit++; if (want6251['11'] > 0) seen.amt++; if (want6251['40'] !== undefined) seen.partIII++; if (want6251['2i'] > 0) seen.iso++
  if (want6251['4_mfs_addition']) seen.mfsAdd++; if (want6251['5'] > 0 && want6251['5'] < ({ 2026: { mfj: 140200, qss: 140200, mfs: 70100 }, 2025: { mfj: 137000, qss: 137000, mfs: 68500 } }[YEAR][r.filing_status] || (Y25 ? 88100 : 90100))) seen.phaseout++
  if (want6251['8'] > 0) seen.amtftc++; if (r.senior_deduction > 0) seen.senior++
}
for (const b of bad.slice(0, 15)) console.log(b)
console.log(`  exercised: ${Object.entries(seen).map(([k, v]) => `${k} ${v}`).join(', ')}; skipped ${skipped} (stops: ${JSON.stringify(stops)})`)
console.log(`Random NIIT/AMT (Forms 8960, 6251) cross-check (${YEAR}): ${rows.length - bad.length} of ${rows.length} households agree with the independent reference.`)
process.exit(bad.length || rows.length < N * 0.6 ? 1 : 0)
