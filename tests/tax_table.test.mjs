// Check 3a: the graph must reproduce every row of the 2026 Tax Table printed in the
// draft Form 1040 instructions, for all four columns, at the bottom and top of each row.
import fs from 'node:fs'
// node tests/tax_table.test.mjs [2026|2025]
const YEAR = process.argv[2] || '2026'
const { evaluate } = await import(YEAR === '2026' ? '../mcp/engine.mjs' : `../mcp/engine.mjs?year=${YEAR}`)
const rows = JSON.parse(fs.readFileSync(new URL(`./tax_table_${YEAR}.json`, import.meta.url)))
const cols = { single: 2, mfj: 3, mfs: 4, hoh: 5 }
const base = { answers: { hasForeignAccountOrTrust: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOutOfScopeInterestItems: false } }
let checked = 0, bad = []
for (const r of rows) for (const [st, c] of Object.entries(cols)) for (const income of [r[0], r[1] - 1]) {
  if (income < 0) continue
  const out = evaluate({ ...base, filingStatus: st, answers: { ...base.answers, taxableIncome: income } })
  const tax = out.lines.find(l => l.fact === '/form1040Line16').value
  checked++
  if (tax !== r[c]) bad.push(`${st} income ${income}: graph ${tax}, Tax Table ${r[c]}`)
}
console.log(`${YEAR} Tax Table: ${checked - bad.length} of ${checked} lookups match (${rows.length} rows x 4 filing statuses x 2 incomes)`)
if (bad.length) { console.log(bad.slice(0, 20).join('\n')); process.exit(1) }
