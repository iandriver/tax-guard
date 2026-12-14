// IRA basis record (mcp/ira_ledger.mjs): year-to-year carry of traditional and Roth basis.
// 1. The Form 5329 instructions' worked example, end to end through the record: 2026 payout, recapture 22,000, and the
//    $1,000 of the 2023 untaxed part that the instructions say is left for the next payout.
// 2. Random two-year chains (2025 then 2026 returns): each year's carry must match the IRS formulas directly
//    (line 22 worksheet: max(line 22 - line 19, 0) + later contributions; line 24 chart: max(line 24 - line 23, 0) + later
//    conversions; line 14 for traditional basis), and the graph's recapture must match a plain walk over the record's layers.
import assert from 'node:assert/strict'
import { inputsFromRecord, rollForward, takeFromConversions, checkRecord } from '../mcp/ira_ledger.mjs'
const E = { 2025: await import('../mcp/engine.mjs?year=2025'), 2026: await import('../mcp/engine.mjs?year=2026') }
const c2 = x => Math.round(x * 100) / 100
const answers = y => ({ hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
  hasOtherIncomeOrAdjustments: false, iraSpecialCases: false, niitOtherItems: false, amtOtherItems: false, form5329OtherParts: false,
  [`youBornBefore${y === 2026 ? 1962 : 1961}`]: false, [`spouseBornBefore${y === 2026 ? 1962 : 1961}`]: false })
const DED = { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0 }
let checks = 0

// 1. Form 5329 instructions example
{
  const rec = { year: 2025, people: { you: { traditionalBasis: 0, rothContributionBasis: 4000, firstRothYear: 2022,
    rothConversions: [{ year: 2022, taxable: 15000, nontaxable: 5000 }, { year: 2023, taxable: 7000, nontaxable: 3000 }] } } }
  const { form8606 } = inputsFromRecord(rec, 2026)
  const input = { filingStatus: 'single', retirement: [{ payer: 'Roth', box1: 33000, box2a: 0, codes: 'J', rolledOver: 0, earlyExceptionClaimed: false }],
    answers: { ...answers(2026), iraBasisOrConversion: false }, deductions: DED, form8606 }
  const out = E[2026].evaluate(input)
  assert.deepEqual(out.questions, []); assert.deepEqual(out.stops, [])
  assert.equal(out.fact('/form5329YouLine1'), 22000); assert.equal(out.fact('/schedule2Line5'), 2200); checks += 2
  const { record } = rollForward(rec, out, 2026)
  assert.equal(record.people.you.rothContributionBasis, 0)
  assert.deepEqual(record.people.you.rothConversions, [{ year: 2023, taxable: 0, nontaxable: 1000 }]); checks += 2
  assert.throws(() => inputsFromRecord(rec, 2027), /roll it forward one year at a time/i); checks++
  assert.throws(() => checkRecord({ year: 2025, people: { you: { rothConversions: [{ year: 2024, taxable: 1 }, { year: 2023, taxable: 1 }] } } }), /oldest first/); checks++
}

// 2. random two-year chains
let seed = 20261212; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = m => Math.floor(rnd() * m)
const N = Number(process.argv[2] || 400)
let recaptures = 0, carried = 0
for (let i = 0; i < N; i++) {
  const conv = []
  for (let y = 2019; y <= 2024; y++) if (rnd() < 0.35) conv.push({ year: y, taxable: pick([0, amt(20000)]), nontaxable: pick([0, 0, amt(7000)]) })
  let rec = { year: 2024, people: { you: { traditionalBasis: pick([0, amt(30000)]), rothContributionBasis: pick([0, amt(40000)]), rothConversions: conv.filter(c => c.taxable + c.nontaxable > 0), firstRothYear: pick([2015, 2019, 2023, null]) } } }
  for (const y of [2025, 2026]) {
    const p = rec.people.you
    const rothContributions = rnd() < 0.4 ? pick([7000, 7500, amt(7000)]) : 0
    const { form8606 } = inputsFromRecord(rec, y, { you: { rothContributions } })
    const retirement = []
    let iraBasis = false
    if (rnd() < 0.6) {   // a conversion (backdoor or taxable), all of the payout converted
      const box1 = pick([7000, amt(50000)])
      retirement.push({ payer: 'IRA', ira: true, codes: '2', box1, box2a: box1, rolledOver: 0, qcd: 0, convertedToRoth: box1 })
      Object.assign(form8606.you, { nondeductibleContributions: 0, yearEndValue: pick([0, 0, amt(100000)]) })
      iraBasis = true
    }
    const early = rnd() < 0.6
    if (rnd() < 0.7) retirement.push({ payer: 'Roth', box1: pick([amt(10000), amt(60000), amt(150000)]), box2a: 0, codes: early ? 'J' : 'T', rolledOver: 0, ...(early ? { earlyExceptionClaimed: false } : { rothFiveYearsMet: false }) })
    const out = E[y].evaluate({ filingStatus: 'single', retirement, answers: { ...answers(y), iraBasisOrConversion: iraBasis }, deductions: DED, form8606 })
    assert.deepEqual(out.questions.map(q => q.answerKey), [], `chain ${i} ${y}`); assert.deepEqual(out.stops.map(s => s.fact), [], `chain ${i} ${y}`)
    const L = l => out.fact(`/form8606You${l}`)
    // the graph's recapture vs. a plain walk over the record's layers (this year's conversion appended last)
    if (early && L('Line19') > 0) {
      const layers = [...p.rothConversions, { year: y, taxable: c2(L('Line18')), nontaxable: c2(L('Line11')) }]
      const walk = takeFromConversions(layers, L('Line23'))
      const rec5 = c2(walk.used.filter(u => u.year >= y - 4).reduce((s, u) => s + u.taxable, 0))
      assert.equal(out.fact('/form8606YouRecapture'), rec5, `chain ${i} ${y}: recapture`); checks++
      if (rec5 > 0) recaptures++
    }
    const { record } = rollForward(rec, out, y, { you: { rothContributions } })
    const q = record.people.you
    const l19 = L('Line19') || 0
    // line 22 worksheet and line 24 chart, straight from the IRS formulas
    const want22 = l19 > 0 ? Math.max(L('Line22') - l19, 0) : c2(p.rothContributionBasis + rothContributions)
    const tot = cs => c2(cs.reduce((s, c) => s + c.taxable + c.nontaxable, 0))
    const want24 = l19 > 0 ? Math.max(c2(L('Line24') - L('Line23')), 0) : c2(tot(p.rothConversions) + L('Line18') + L('Line11'))
    assert.equal(q.rothContributionBasis, c2(want22), `chain ${i} ${y}: line 22 carry`)
    assert.equal(tot(q.rothConversions), c2(want24), `chain ${i} ${y}: line 24 carry`)
    assert.equal(q.traditionalBasis, iraBasis ? c2(L('Line14')) : p.traditionalBasis, `chain ${i} ${y}: line 14 carry`)
    checks += 3; carried++
    rec = record
  }
}
console.log(`  exercised: ${carried} year-to-year carries, ${recaptures} with a recapture amount`)
console.log(`IRA basis record: ${checks} checks pass (the Form 5329 worked example and ${N} random two-year chains, 2025 then 2026).`)
