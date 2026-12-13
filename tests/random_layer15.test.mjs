// Check 4 for layer 15: random households, graph vs. tests/reference_layer15.py (Form 8863, its Credit Limit
// Worksheet and the Student Loan Interest Deduction Worksheet, typed from the form text). The reference gets the
// upstream lines (Form 1040 line 9, Schedule 1 lines 13/15/18, line 18 tax, Schedule 3 lines 1-2) from the graph's
// own output, which the other random tests check; it figures line 21, MAGI and Form 8863 itself.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261215; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.3) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const yes = p => rnd() < p
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const joint = filingStatus === 'mfj'
  const near = yes(0.35)   // put a third of households in the phase-out ranges
  const wages = near ? (joint ? 158000 + amt(50000, false) : 79000 + amt(24000, false)) : joint ? 20000 + amt(200000, false) : 10000 + amt(110000, false)
  const students = Array.from({ length: Math.floor(rnd() * 4) }, (_, i) => ({ name: `S${i}`, isDependent: yes(0.5), received1098T: yes(0.92), idOk: yes(0.92),
    tuitionPaid: amt(pick([3000, 8000, 20000])), courseMaterials: yes(0.4) ? amt(1500) : 0, taxFreeAssistance: yes(0.4) ? amt(8000) : 0,
    refunds: yes(0.15) ? amt(1500) : 0, paidWith529: yes(0.2) ? amt(5000) : 0,
    aotcClaimed4Years: yes(0.15), halfTimeDegree: yes(0.8), firstFourYearsDone: yes(0.3), felonyDrug: yes(0.03) }))
  const loan = yes(0.5) ? { studentLoanInterestPaid: amt(4000), ...(yes(0.15) ? { studentLoanPaidFrom529Earnings: amt(800) } : {}) } : {}
  const interest = yes(0.4) ? [{ payer: 'Bank', box1: amt(3000), ...(yes(0.2) ? { box2: amt(200) } : {}) }] : []
  const answers = { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasOtherIncomeOrAdjustments: false, youBornBefore1962: false, spouseBornBefore1962: false, schedule1AValidSsn: true, ...NO_FAMILY_CREDITS,
    owesScheduleTwoPartOne: false, hasOtherNonrefundableCredits: false, educationSpecialCases: false, educationFilerIdOk: yes(0.9),
    aotcRefundNotAllowed: yes(0.25), studentLoanQualifies: yes(0.85), ...(Y25 ? {} : { publicBenefitEligible: true }) }
  const deductions = { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, ...loan, ...(filingStatus === 'mfs' ? { spouseItemizes: false } : {}) }
  cases.push({ id, filingStatus, w2s: [{ employer: 'A', box1: wages, isSpouse: false }], interest, students, deductions, answers })
}
const rows = [], outs = {}
let skipped = 0
const stops = {}
for (const c of cases) {
  const { id, ...input } = c
  const out = evaluate(input)
  if (out.stops.length) { skipped++; for (const s of out.stops) stops[s.fact] = (stops[s.fact] || 0) + 1; continue }
  if (out.questions.length) { console.log(`#${id} q=${out.questions.map(q => q.where + '.' + q.answerKey).join(',')}`); skipped++; continue }
  const L = Object.fromEntries(out.lines.map(l => [l.fact, l.value]))
  outs[id] = { out, L }
  const a = c.answers, d = c.deductions
  rows.push({ id, year: YEAR, filingStatus: c.filingStatus, filerIdOk: a.educationFilerIdOk, under24NoRefund: a.aotcRefundNotAllowed,
    tax: L['/form1040Line18'], otherCredits: (L['/schedule3Line1'] || 0) + (L['/schedule3Line2'] || 0), line9: L['/form1040Line9'],
    adjustments: (L['/schedule1Line13'] || 0) + (L['/schedule1Line15'] || 0) + (L['/schedule1Line18'] || 0),
    loan: { interestPaid: d.studentLoanInterestPaid || 0, paidFrom529Earnings: d.studentLoanPaidFrom529Earnings || 0, qualifies: a.studentLoanQualifies },
    students: c.students })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_layer15.py', import.meta.url).pathname], { input: rows.map(r => JSON.stringify(r)).join('\n'), maxBuffer: 64 << 20 })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
const seen = { aotc: 0, llc: 0, phaseout: 0, refundBlocked: 0, limitBinds: 0, loanPhaseout: 0, leftOut: 0 }
for (const r of rows) {
  const { out, L } = outs[r.id], R = ref[r.id], diffs = []
  const eq = (what, g, w) => { if ((g ?? 0) !== (w ?? 0)) diffs.push(`${what} ${g} vs ${w}`) }
  eq('sch1 line21', L['/schedule1Line21'], R.line21)
  eq('AGI', L['/adjustedGrossIncome'], R.magi)
  const S = out.studentLoanWorksheet
  if (S) { eq('sli1', S.line1, R.sli['1']); eq('sli4', S.line4, R.sli['4']); eq('sli6', S.line6, R.sli['6']); eq('sli8', S.line8, R.sli['8'])
    if (R.sli['6'] > 0 && S.line1 > 0) eq('sli7', Math.round(S.line7 * 1000), R.sli['7']) }
  eq('1040 line29', L['/form1040Line29'], R.f8863['8'])
  eq('sch3 line3', L['/schedule3Line3'], R.f8863['19'])
  const F = out.form8863
  if (F) {
    for (const l of ['1', '4', '7', '8', '9', '10', '11', '12', '18', '19']) eq(`8863/${l}`, F.lines[`line${l}`], R.f8863[l])
    if (R.f8863['6'] !== null && F.lines.line1 > 0) eq('8863/6', Math.round(F.lines.line6 * 1000), R.f8863['6'])
    F.students.forEach((s, i) => { for (const l of ['27', '28', '29', '30', '31']) eq(`student${i}/${l}`, s[`line${l}`], R.students[i][l]) })
  }
  if (diffs.length) bad.push(`#${r.id} ${r.filingStatus} ${diffs.join('; ')}`)
  if (R.f8863['1'] > 0) seen.aotc++; if (R.f8863['10'] > 0) seen.llc++; if (R.f8863['6'] !== null && R.f8863['6'] < 1000 && R.f8863['7'] + R.f8863['18'] > 0) seen.phaseout++
  if (R.f8863['7'] > 0 && R.f8863['8'] === 0) seen.refundBlocked++; if (R.f8863['19'] < R.f8863['9'] + R.f8863['18']) seen.limitBinds++
  if (R.sli['7'] > 0 && R.sli['1'] > 0) seen.loanPhaseout++; if (out.flags.some(f => f.fact === '/flagsEducationNo1098T')) seen.leftOut++
}
for (const b of bad.slice(0, 15)) console.log(b)
console.log(`  exercised: ${Object.entries(seen).map(([k, v]) => `${k} ${v}`).join(', ')}; skipped ${skipped} (stops: ${JSON.stringify(stops)})`)
console.log(`Random education (Form 8863, student loan interest) cross-check (${YEAR}): ${rows.length - bad.length} of ${rows.length} households agree with the independent reference.`)
process.exit(bad.length || rows.length < N * 0.6 ? 1 : 0)
