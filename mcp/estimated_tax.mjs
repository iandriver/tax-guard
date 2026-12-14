// Underpayment penalty (Form 2210, regular method) and next year's estimated tax (Form 1040-ES).
//
// Why outside the graph: the penalty depends on when each payment was made. It is interest, figured separately for each of
// the four due dates, on whatever part of that installment was still unpaid, day by day, at the IRS rate for each quarter.
// That is a walk over dated payments, which the Fact Graph has no way to express. The numbers it starts from (Form 1040
// line 22, the Schedule 2 taxes, refundable credits, withholding) come from the checked graph.
//
// The walk: each required installment is 25% of the required annual payment. Payments (withholding counted as four equal
// parts on the due dates, last year's overpayment on April 15, each estimated payment on its date, the balance paid with the
// return on the filing date or April 15) are applied oldest installment first. Any part of an installment paid after its due
// date, or never paid before April 15, owes amount x days / 365 x rate for each rate period it stays unpaid
// (rules est.payment_order, est.penalty, est.rates). tests/reference_layer16.py figures the same thing the way the form lays it
// out (Section A lines 10-18, then the penalty worksheet) and tests/random_layer16.test.mjs compares them.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const PARAMS = {}
export function params(year) {
  return PARAMS[year] ??= JSON.parse(fs.readFileSync(path.join(ROOT, 'graph', year === 2025 ? 'ty2025' : '', 'estimated_tax.json'), 'utf8'))
}
const ENG = {}
async function eng(y) { const spec = `./engine.mjs?year=${y}`; return ENG[y] ??= await import(spec) }

const num = v => (v === undefined || v === null || v === '' ? 0 : Number(v))
// cents, half up; toPrecision first so 8848.675 stored as 8848.67499... still rounds up
const c2 = x => Math.sign(x) * Math.round(Number((Math.abs(x) * 100).toPrecision(12))) / 100
const dollars = x => Math.sign(x) * Math.floor(Math.abs(x) + 0.5)
const day = s => { const d = new Date(s + 'T00:00:00Z'); if (isNaN(d)) throw new Error(`not a date (use YYYY-MM-DD): ${s}`); return d }
const iso = d => d.toISOString().slice(0, 10)
const days = (a, b) => Math.round((day(b) - day(a)) / 86400000)
const addDays = (s, n) => iso(new Date(day(s).getTime() + n * 86400000))
const isWeekend = s => [0, 6].includes(day(s).getUTCDay())
export const PENALTY_RULES = ['est.who_owes', 'est.current_tax', 'est.withholding', 'est.prior_year', 'est.installments', 'est.payment_order', 'est.penalty', 'est.rates']
export const ES_RULES = ['es.required_payment', 'es.no_payments_needed', 'es.installments', 'est.withholding']

/** A payment on the first business day after a due date that falls on a weekend counts as made on the due date. */
function onTimeDate(paid, due) {
  if (paid <= due || !isWeekend(due)) return paid
  let next = due
  while (isWeekend(next)) next = addDays(next, 1)
  return paid <= next ? due : paid
}

/** The amounts Form 2210 Part I starts from, read off the checked return. */
export function returnNumbers(out) {
  const f = p => out.fact(p)
  const need = (p, what) => { const v = f(p); if (v === null || v === undefined) throw new Error(`${what} (${p}) is not figured yet: answer the checker's questions first`); return v }
  const otherTaxParts = { selfEmploymentTax: '/schedule2Line4', earlyPayoutTax: '/schedule2Line5', netInvestmentIncomeTax: '/schedule2Line6',
    additionalMedicareTax: '/schedule2Line11', additionalMedicareTaxWages: '/schedule2Line17b', hsaAdditionalTax: '/schedule2Line13c' }
  const refundableParts = { earnedIncomeCredit: '/form1040Line27a', additionalChildTaxCredit: '/form1040Line28', refundableAmericanOpportunityCredit: '/form1040Line29' }
  const withholdingParts = { w2: '/form1040Line25a', form1099s: '/form1040Line25b', other: '/form1040Line25c', excessSocialSecurity: '/schedule3Line11' }
  const pick = m => Object.fromEntries(Object.entries(m).map(([k, p]) => [k, f(p) ?? 0]))
  // Form 2210 line 2 counts only the additional tax on distributions from Form 5329, not the 6% excess contribution or
  // RMD taxes (i2210: "additional tax on distributions only"). 2026 keeps those on Schedule 2 line 18; 2025 adds them into line 8.
  const excess5329 = (f('/form5329YouExcessTaxes') ?? 0) + (f('/form5329SpouseExcessTaxes') ?? 0)
  const earlyOnly = v => (f('/schedule2Line18') ?? 0) > 0 || !excess5329 ? v : Math.max(v - Math.round(excess5329), 0)
  return { line22: need('/form1040Line22', 'Form 1040 line 22'), agi: f('/adjustedGrossIncome') ?? f('/form1040Line11a'),
    otherTaxParts: { ...pick(otherTaxParts), earlyPayoutTax: earlyOnly(f('/schedule2Line5') ?? 0) }, refundableParts: pick(refundableParts), withholdingParts: Object.fromEntries(Object.entries(withholdingParts).map(([k, p]) => [k, f(p)])),
    filingStatus: out.fact('/filingStatus') }
}

/**
 * Form 2210 for the year of `nums` (from returnNumbers or typed).
 * opts: {
 *   priorYear: { tax, agi, fullYear = true }   last year's tax figured like line 4 (line 22 + the same Schedule 2 taxes - refundable credits) and AGI
 *   noPriorReturn: true                         no return last year, or a short year (line 9 = line 5)
 *   estimatedPayments: [{ date: 'YYYY-MM-DD', amount }]
 *   priorYearOverpaymentApplied                 last year's refund applied to this year (counts as paid April 15)
 *   filingDate: 'YYYY-MM-DD'                    when the return is (or will be) filed and the balance paid (default: April 15)
 *   paidWithReturn                              amount paid with the return (default: line 4 less every payment above, if more than 0)
 *   otherTaxes, otherRefundableCredits          Schedule 2 taxes and refundable credits the checker doesn't figure
 *   withholding                                 typed total, when the checker can't figure lines 25a-25c
 *   farmerOrFisher                              two-thirds of gross income from farming or fishing (stops: Form 2210-F)
 * }
 */
export function form2210(nums, opts = {}, taxYear = 2026) {
  const P = params(taxYear)
  const stops = [], flags = [], notes = []
  if (opts.farmerOrFisher) stops.push('Farmers and fishers use Form 2210-F (66 2/3% instead of 90%, and March 1 payment rules): not encoded.')
  const line1 = num(nums.line22)
  const line2 = c2(Object.values(nums.otherTaxParts || {}).reduce((s, x) => s + num(x), 0) + num(opts.otherTaxes))
  const line3 = c2(Object.values(nums.refundableParts || {}).reduce((s, x) => s + num(x), 0) + num(opts.otherRefundableCredits))
  const line4 = c2(line1 + line2 - line3)
  let withholding
  if (opts.withholding !== undefined) withholding = num(opts.withholding)
  else {
    const w = Object.values(nums.withholdingParts || {})
    if (w.some(x => x === null || x === undefined)) throw new Error('Withholding (Form 1040 lines 25a-25c) is not figured by the checker for this return (other income). Pass withholding: the total of lines 25d and Schedule 3 line 11.')
    withholding = w.reduce((s, x) => s + num(x), 0)
  }
  const line5 = c2(line4 * P.current_year_rate.rate)
  const line6 = c2(withholding)
  const line7 = c2(line4 - line6)
  const r = { taxYear, part1: { line1, line2, line3, line4, line5, line6, line7 }, stops, flags, notes }
  const done = why => Object.assign(r, { owesPenalty: false, penalty: 0, why })
  if (line4 < P.min_owed.value) return done(`Line 4 (this year's tax, ${line4}) is under $1,000: no penalty.`)
  if (line7 < P.min_owed.value) return done(`Line 7 (tax less withholding, ${line7}) is under $1,000: no penalty.`)
  let line8 = null
  if (opts.noPriorReturn || opts.priorYear?.fullYear === false) notes.push('No return last year, or a short year: line 8 is skipped and line 9 is line 5.')
  else {
    if (opts.priorYear?.tax === undefined) throw new Error('Pass priorYear: { tax, agi } (last year\'s tax figured like line 4, and last year\'s AGI), or noPriorReturn: true')
    if (num(opts.priorYear.tax) <= 0) return done('No tax last year (a full 12-month year, U.S. citizen or resident all year): no penalty. Confirm the citizen or resident part with the filer.')
    const mfs = nums.filingStatus === 'marriedFilingSeparately' || nums.filingStatus === 'mfs'
    const high = num(opts.priorYear.agi) > (mfs ? P.high_income_agi.mfs : P.high_income_agi.other)
    line8 = c2(num(opts.priorYear.tax) * (high ? P.high_income_rate.rate : 1))
    if (high) notes.push(`Last year's AGI was over $${(mfs ? P.high_income_agi.mfs : P.high_income_agi.other).toLocaleString()}: line 8 is 110% of last year's tax.`)
  }
  const line9 = line8 === null ? line5 : Math.min(line5, line8)
  Object.assign(r.part1, { line8, line9 })
  if (line6 >= line9) return done(`Withholding (line 6, ${line6}) covers the required annual payment (line 9, ${line9}): no penalty.`)

  // Part III, regular method
  const due = P.due_dates.dates, end = P.return_due.date
  const inst = c2(line9 * P.installment_share.rate)
  const pays = []
  due.forEach((d, k) => pays.push({ date: d, amount: c2(line6 / 4), what: `withholding, one-fourth (column ${'abcd'[k]})` }))
  if (num(opts.priorYearOverpaymentApplied) > 0) pays.push({ date: due[0], amount: num(opts.priorYearOverpaymentApplied), what: 'last year\'s overpayment applied' })
  for (const [i, p] of (opts.estimatedPayments || []).entries()) {
    if (!(num(p.amount) > 0)) throw new Error(`estimatedPayments[${i}].amount must be more than 0`)
    const k = due.findIndex(d => p.date <= d || onTimeDate(p.date, d) === d)
    pays.push({ date: k >= 0 ? onTimeDate(p.date, due[k]) : p.date, amount: num(p.amount), what: `estimated payment of ${p.date}` })
  }
  const filing = opts.filingDate || end
  const paidSoFar = pays.reduce((s, p) => s + p.amount, 0)
  const withReturn = opts.paidWithReturn !== undefined ? num(opts.paidWithReturn) : Math.max(c2(line4 - paidSoFar), 0)
  if (withReturn > 0) {
    let jan = P.january_rule_date.date
    while (isWeekend(jan)) jan = addDays(jan, 1)   // Jan 31, 2027 is a Sunday: the 2026 Form 1040-ES says February 1, 2027
    if (filing <= jan) { pays.push({ date: due[3], amount: withReturn, what: 'paid with a return filed by January 31 (counts for January 15)' }); notes.push(`Filed and paid by ${jan}: the payment with the return counts toward the January 15 installment.`) }
    else pays.push({ date: filing < end ? filing : end, amount: withReturn, what: 'paid with the return' })
  }
  pays.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0))
  // Section A view: payments by column and the underpayment left at each due date (line 17)
  const columns = due.map((d, k) => ({ dueDate: d, line10: inst, line11: c2(pays.filter(p => p.date <= d && (k === 0 || p.date > due[k - 1])).reduce((s, p) => s + p.amount, 0)) }))
  // the walk
  const left = due.map(() => inst), pieces = []
  for (const p of pays) {
    let amt = p.amount
    for (let k = 0; k < 4 && amt > 0.000001; k++) {
      if (left[k] <= 0.000001) continue
      const take = Math.min(amt, left[k])
      if (p.date > due[k]) pieces.push({ column: 'abcd'[k], amount: c2(take), from: due[k], to: p.date < end ? p.date : end, paidBy: p.what })
      left[k] = c2(left[k] - take); amt = c2(amt - take)
    }
  }
  left.forEach((x, k) => { if (x > 0) pieces.push({ column: 'abcd'[k], amount: c2(x), from: due[k], to: end, paidBy: 'not paid by the return due date' }) })
  // line 17 per column: what was still owed at the due date
  due.forEach((d, k) => { columns[k].line17 = c2(pieces.filter(x => x.column === 'abcd'[k]).reduce((s, x) => s + x.amount, 0)) })
  const work = []
  for (const pc of pieces) {
    for (const rp of P.rate_periods) {
      const a = pc.from > addDays(rp.start, -1) ? pc.from : addDays(rp.start, -1)
      const b = pc.to < rp.end ? pc.to : rp.end
      const n = days(a, b)
      if (n <= 0) continue
      work.push({ column: pc.column, period: `${rp.start} to ${rp.end}`, underpayment: pc.amount, days: n, rate: rp.rate, penalty: c2(pc.amount * n / 365 * rp.rate), paidBy: pc.paidBy })
    }
  }
  const exact = c2(work.reduce((s, w) => s + w.penalty, 0))
  if (pieces.some(pc => pc.paidBy.startsWith('withholding') && pc.amount > 0))
    flags.push('Some withholding paid an earlier installment that was short. This follows the law (payments go to the earliest unpaid installment, and withholding counts as paid evenly on the due dates). The worksheet in the Form 2210 instructions says not to list withholding on line 1b; software that follows that line literally may show a higher penalty than this one.')
  flags.push('If income came unevenly (a big gain or bonus late in the year), the annualized income installment method (Schedule AI, box C) may lower or remove this penalty; it is not figured here.')
  flags.push('If most of the tax was withheld late in the year, treating withholding as paid on its actual dates (box D) can only be chosen with the pay records; not figured here.')
  return Object.assign(r, { owesPenalty: exact > 0, penalty: dollars(exact), penaltyCents: exact, partIII: { installment: inst, columns, payments: pays }, worksheet: work,
    why: exact > 0 ? 'Some installments were paid late or not at all; the penalty is interest on each late part.' : 'Every installment was paid on time.' })
}

/**
 * Next year's estimated payments (Form 1040-ES worksheet lines 12-15), from this year's Form 2210 line 4 and AGI.
 * opts: { expectedTax (next year's tax, line 11c, if the filer has an estimate), expectedWithholding (line 13; default this
 *         year's), overpaymentApplied (this year's refund applied to next year), nextYearFilingStatus }
 */
export function form1040es(thisYear, opts = {}, taxYear = 2026) {
  const P = params(taxYear)
  const notes = [], flags = []
  const tax = c2(thisYear.part1.line4)
  const mfs = (opts.nextYearFilingStatus ?? thisYear.filingStatus) === 'mfs' || (opts.nextYearFilingStatus ?? thisYear.filingStatus) === 'marriedFilingSeparately'
  const high = num(thisYear.agi) > (mfs ? P.high_income_agi.mfs : P.high_income_agi.other)
  const line12b = c2(Math.max(tax, 0) * (high ? P.high_income_rate.rate : 1))
  const hasEst = opts.expectedTax !== undefined
  const line11c = hasEst ? Math.max(num(opts.expectedTax), 0) : null
  const line12a = hasEst ? c2(line11c * P.current_year_rate.rate) : null
  const line12c = hasEst ? Math.min(line12a, line12b) : line12b
  const line13 = opts.expectedWithholding !== undefined ? num(opts.expectedWithholding) : thisYear.part1.line6
  if (opts.expectedWithholding === undefined) notes.push(`Line 13 assumes next year's withholding equals this year's (${line13}). Pass expectedWithholding if pay or W-4 will change.`)
  const line14a = c2(line12c - line13)
  const line14b = hasEst ? c2(line11c - line13) : null
  const dates = P.next_year_due_dates.dates
  if (!P.next_year_due_dates.sources.length) flags.push(`The ${taxYear + 1} Form 1040-ES is not out yet (the IRS posts it in January). These due dates follow the general rule and the weekend and holiday rule; check them against the form.`)
  const r = { nextYear: taxYear + 1, lines: { line11c, line12a, line12b, line12c, line13, line14a, line14b }, highIncome: high, notes, flags }
  if (high) notes.push(`This year's AGI is over $${(mfs ? P.high_income_agi.mfs : P.high_income_agi.other).toLocaleString()}: the prior-year safe harbor is 110% of this year's tax.`)
  if (line14a <= 0) return Object.assign(r, { required: false, why: 'Expected withholding covers the required annual payment (line 14a is 0 or less): no estimated payments needed.', payments: [] })
  if (hasEst && line14b < P.min_owed.value) return Object.assign(r, { required: false, why: 'Expected tax less withholding is under $1,000 (line 14b): no estimated payments needed.', payments: [] })
  const quarter = c2(line14a * P.installment_share.rate)
  let credit = num(opts.overpaymentApplied)
  const payments = dates.map((d, k) => { const take = Math.min(credit, quarter); credit = c2(credit - take); return { dueDate: d, amount: c2(quarter - take), roundedUp: Math.ceil(quarter - take - 0.000001), overpaymentUsed: c2(take) } })
  notes.push(hasEst ? (line12c === line12b ? 'The prior-year amount (line 12b) is smaller than 90% of your estimate, so it is the target.' : '90% of your estimate (line 12a) is smaller than the prior-year amount, so it is the target; if income turns out higher, the prior-year amount (line 12b) is the one that is safe whatever happens.')
    : 'No estimate of next year\'s tax was given, so the target is the prior-year amount (line 12b). Paid on time, it avoids the penalty however next year turns out; the rest is due with the return.')
  notes.push('Withholding counts as paid evenly through the year, so raising W-4 withholding later in the year also covers earlier installments; estimated payments count only from the day they are made.')
  return Object.assign(r, { required: true, why: `Pay ${quarter} each quarter (a quarter of line 14a).`, quarterly: quarter, payments })
}

/** Run the checker, then Form 2210 and Form 1040-ES on its numbers. */
export async function estimatedTax(input, opts = {}, { taxYear = 2026 } = {}) {
  const E = await eng(taxYear)
  const out = E.evaluate(input)
  if (out.questions.length) { const e = new Error(`Answer the checker's questions first (${out.questions.length} left). First: ${out.questions[0].question}`); e.questions = out.questions; throw e }
  if (out.stops.length) { const e = new Error(`The return has situations the checker doesn't cover (${out.stops.map(s => s.reason).join('; ')}), so its tax isn't final.`); e.stops = out.stops; throw e }
  const nums = returnNumbers(out)
  const f2210 = form2210(nums, opts, taxYear)
  const es = form1040es({ ...f2210, agi: nums.agi, filingStatus: nums.filingStatus }, opts.nextYear || {}, taxYear)
  return { taxYear, form2210: f2210, form1040es: es, from_the_return: nums, citations: { penalty: E.cite(PENALTY_RULES), estimates: E.cite(ES_RULES) } }
}
