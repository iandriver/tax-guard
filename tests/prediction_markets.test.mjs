// Layer 10 guard: the same contracts figured three ways. Expected taxes were worked by hand from the
// 2026 Tax Table rules (midpoint of the $50 row) and the Qualified Dividends and Capital Gain Tax Worksheet:
//   single, W-2 wages $60,000, standard deduction $16,100, so taxable income without contracts is $43,900.
//   $10,000 won / $10,000 lost: capital and 1256 net $0 -> tax $5,023; gambling: +$10,000 income, losses
//     useless with the standard deduction -> taxable $53,900 -> 1,240 + 4,560 + 22% x 3,525 = $6,576.
//   $4,000 won / $12,000 lost: capital and 1256 -> -$3,000 -> taxable $40,900 -> $4,663; gambling -> $47,900 -> $5,503.
//   $15,000 won / $5,000 lost: capital (all short-term) -> $53,900 ordinary -> $6,576; 1256 -> $6,000 long-term,
//     $1,550 at 0% and $4,450 at 15% on top of $5,503 -> $6,171; gambling (worked below) -> $7,676.
import { compareTreatments } from '../mcp/prediction_markets.mjs'
import { readStatement } from '../mcp/import_pm.mjs'
let fail = 0
const eq = (name, got, want) => { const ok = got === want; if (!ok) fail++; console.log(`${ok ? 'ok  ' : 'FAIL'}  ${name}${ok ? '' : `: got ${got}, want ${want}`}`) }
const base = { filingStatus: 'single', w2s: [{ employer: 'E', box1: 60000, box2: 6000, box5: 60000 }],
  answers: { hasForeignAccountOrTrust: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOutOfScopeInterestItems: false, hasOtherIncomeOrAdjustments: false,
    youBornBefore1962: false, deferralsOverLimitAreCatchUp: true, anyEmployerStockSales: false, hasUnreportedWashSale: false },
  deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0, medicalExpenses: 0, mortgageSpecialSituations: false } }
const tax = r => Object.fromEntries(Object.entries(r.results).map(([k, v]) => [k, v.taxLine16]))
let r = await compareTreatments(base, { wins: 10000, losses: 10000 })
eq('break-even: capital', tax(r).capital, 5023); eq('break-even: 1256', tax(r).s1256, 5023); eq('break-even: gambling', tax(r).gambling, 6576)
eq('never settled', r.settled, false)
eq('no reading is recommended', JSON.stringify(r).includes('recommended'), false)
eq('warns standard deduction trap', r.warnings.some(w => w.includes('reduce nothing')), true)
eq('warns 90% limit', r.warnings.some(w => w.includes('90%')), true)
r = await compareTreatments(base, { wins: 4000, losses: 12000 })
eq('net loss: capital', tax(r).capital, 4663); eq('net loss: 1256', tax(r).s1256, 4663); eq('net loss: gambling', tax(r).gambling, 5503)
eq('net loss: capital carryover about $5,000', r.results.capital.capitalLossCarriedForward, 5000)
r = await compareTreatments(base, { wins: 15000, losses: 5000 })
eq('net gain: capital (short-term)', tax(r).capital, 6576); eq('net gain: 1256 (60% long-term)', tax(r).s1256, 6171)
// gambling: +15,000 income, 5,000 losses useless -> taxable 58,900 -> 1,240 + 4,560 + 22% x (58,925 - 50,400) = 7,675.5 -> 7,676
eq('net gain: gambling', tax(r).gambling, 7676)
// held over a year: capital reading puts it long-term
r = await compareTreatments(base, { wins: 15000, losses: 5000, longTerm: { wins: 15000, losses: 5000 } })
// all long-term: $43,900 ordinary ($5,023) + $5,550 at 0% + $4,450 at 15% ($667.50) = $5,690.50 -> $5,691
eq('held over a year: capital reading is long-term', tax(r).capital, 5691)
// typed AGI: the change from the contracts is added to the AGI the filer typed
const typed = structuredClone(base); typed.answers.hasOtherIncomeOrAdjustments = true; typed.deductions.adjustedGrossIncome = 60000; typed.answers.schedule1AOtherItems = false; typed.answers.otherIncomeIncludesEarnedIncome = false; typed.answers.qbiOtherSources = false
r = await compareTreatments(typed, { wins: 10000, losses: 10000 })
eq('typed AGI: gambling adds winnings', r.results.gambling.agi, 70000); eq('typed AGI: capital adds net 0', r.results.capital.agi, 60000)
// 2025: no 90% limit, but losses still only help an itemizer
r = await compareTreatments({ ...base, answers: { ...Object.fromEntries(Object.entries(base.answers).filter(([k]) => k !== 'youBornBefore1962')), youBornBefore1961: false } }, { wins: 10000, losses: 10000 }, { taxYear: 2025 })
eq('2025 break-even: capital', tax(r).capital, 5075); eq('2025 has no 90% warning', r.warnings.some(w => w.includes('90%')), false)
try { await compareTreatments(base, { wins: -5, losses: 0 }); eq('refuses negative wins', 'no error', 'error') } catch { eq('refuses negative wins', 'error', 'error') }
// statement reader
const s = readStatement('Market,Category,Open Date,Close Date,Cost,Payout,Fees\n"Lakers, Jan 5",Sports,2026-01-02,2026-01-05,"$1,000.00",$0.00,$7.00\nFed,Economics,2026-02-01,2026-03-18,$400.00,$1000.00,$3.50\nOld,Politics,2024-10-01,2026-01-03,$100,$300,$1\nLast year,Sports,2025-12-01,2025-12-05,$50,$100,$0\n', { year: 2026 })
eq('csv wins', s.contracts.wins, 795.5); eq('csv losses', s.contracts.losses, 1007); eq('csv long-term wins', s.contracts.longTerm.wins, 199); eq('csv rows', s.rows_used, 3)
eq('csv pnl column with parentheses', readStatement('Ticker,Realized PnL\nA,(12.50)\nB,40\n').contracts.losses, 12.5)
console.log(`\nprediction markets: ${fail ? fail + ' failed' : 'all pass'}`)
process.exit(fail ? 1 : 0)
