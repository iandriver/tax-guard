// The graph must reproduce every cell of the EIC Table printed in the Form 1040 instructions:
// both filing-status groups, 0 to 3 children, at the bottom of every $50 row and the top of every tenth row.
import fs from 'node:fs'
// node tests/eic_table.test.mjs [2026|2025]
const YEAR = process.argv[2] || '2026'
const { evaluate } = await import(YEAR === '2026' ? '../mcp/engine.mjs' : `../mcp/engine.mjs?year=${YEAR}`)
const { rows, stars } = JSON.parse(fs.readFileSync(new URL(`./eic_table_${YEAR}.json`, import.meta.url)))
// a * cell holds the credit only below the completed phase-out amount its footnote names; from there it is 0
const kid = age => ({ relationship: 'child', age, taxId: 'ssn', livedWithYouOverHalfYear: true, filesJointReturn: false, providedOverHalfOwnSupport: false,
  otherCanClaimAsQualifyingChild: false, livedInUsOverHalfYear: true, citizenOrResident: true })
const answers = { hasOtherIncomeOrAdjustments: false, hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, eicFilerConditions: true, eicQualifyingChildOfAnother: false, eicChildlessAgeHome: true }
let checked = 0; const bad = []
for (const [k, r] of rows.entries()) for (const [st, off] of [['single', 2], ['mfj', 6]]) for (let n = 0; n <= 3; n++) {
  for (const wages of k % 10 === 0 ? [r[0], r[1] - 1] : [r[0]]) {
    const out = evaluate({ filingStatus: st, w2s: [{ box1: wages, isSpouse: false }], answers, deductions: { canBeClaimedAsDependent: false },
      dependents: Array.from({ length: n }, (_, i) => kid(3 + i)) })
    const v = out.fact('/form1040Line27a')
    checked++
    const end = stars[`${r[0]},${off + n}`]
    const want = end && wages >= end ? 0 : r[off + n]
    if (v !== want) bad.push(`${st} ${n} children, earned income ${wages}: graph ${v}, EIC Table ${want}`)
  }
}
console.log(`${YEAR} EIC Table: ${checked - bad.length} of ${checked} lookups match (${rows.length} rows x 2 filing-status columns x 4 child counts)`)
if (bad.length) { console.log(bad.slice(0, 20).join('\n')); process.exit(1) }
