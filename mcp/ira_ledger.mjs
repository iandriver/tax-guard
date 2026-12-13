// IRA basis record: the after-tax money in each person's IRAs, carried from one year's return to the next.
//
// Three numbers decide how much of an IRA payout is taxed, and none of them is printed on a 1099-R:
//   traditionalBasis       after-tax money in traditional, SEP and SIMPLE IRAs (Form 8606 line 14 -> next year's line 2)
//   rothContributionBasis  regular Roth contributions not yet paid out (Form 8606 line 22)
//   rothConversions        conversions and plan rollovers into Roth IRAs not yet paid out (Form 8606 line 24),
//                          kept year by year, oldest first, each split into the part that was taxed and the part that wasn't,
//                          because an early payout that lands on the taxed part of a conversion from the last five years
//                          owes the 10% tax (the "recapture amount", Form 5329 line 1)
// plus firstRothYear, which starts the five-year clock for qualified Roth payouts.
//
// The record is plain JSON the filer keeps (ira_basis_<year>.json). inputsFromRecord turns last year's record into this
// year's Form 8606 answers; rollForward reads this year's checked return and writes next year's record. The ordering rules
// (contributions first, then conversions oldest first, taxed part first) are the Form 8606 line 22 worksheet and line 24
// chart and the Form 5329 line 1 instructions (rules ira.record_*, f5329.recapture).

const num = v => (v === undefined || v === null || v === '' ? 0 : Number(v))
const c2 = x => Math.round(x * 100) / 100
const PEOPLE = ['you', 'spouse']
export const RECORD_RULES = ['ira.record_traditional', 'ira.record_roth_contributions', 'ira.record_roth_conversions', 'f5329.recapture', 'f8606.roth_line19_excluded']

export function emptyPerson() { return { traditionalBasis: 0, rothContributionBasis: 0, rothConversions: [], firstRothYear: null } }

/** Throws on a record that can't be right (negative amounts, conversion years out of order or after the record's year). */
export function checkRecord(rec) {
  const errs = []
  if (!rec || typeof rec !== 'object') throw new Error('record must be an object: { year, people: { you: {...}, spouse: {...} } }')
  if (!Number.isInteger(rec.year)) errs.push('record.year (the last tax year the record covers) must be a year such as 2025')
  for (const [who, p] of Object.entries(rec.people || {})) {
    if (!PEOPLE.includes(who)) { errs.push(`record.people.${who}: known people are you, spouse`); continue }
    for (const k of ['traditionalBasis', 'rothContributionBasis']) if (num(p[k]) < 0) errs.push(`record.people.${who}.${k} can't be negative`)
    let last = -Infinity
    for (const [i, c] of (p.rothConversions || []).entries()) {
      if (!Number.isInteger(c.year)) errs.push(`record.people.${who}.rothConversions[${i}].year must be a year`)
      if (c.year < last) errs.push(`record.people.${who}.rothConversions must be oldest first`)
      if (c.year > rec.year) errs.push(`record.people.${who}.rothConversions[${i}] is from ${c.year}, after the record's year ${rec.year}`)
      if (num(c.taxable) < 0 || num(c.nontaxable) < 0) errs.push(`record.people.${who}.rothConversions[${i}] can't be negative`)
      last = c.year
    }
    if (p.firstRothYear !== null && p.firstRothYear !== undefined && !Number.isInteger(p.firstRothYear)) errs.push(`record.people.${who}.firstRothYear must be a year or null`)
  }
  if (errs.length) throw new Error(errs.join('; '))
}

/**
 * This year's Form 8606 answers from last year's record.
 * thisYear: { you: { rothContributions } } regular Roth contributions made for this tax year (they count on line 22 this year).
 * Returns form8606 (merge into the tax input), rothFiveYearsMet per person (the answer for any code T 1099-R), and notes.
 */
export function inputsFromRecord(record, taxYear, thisYear = {}) {
  checkRecord(record)
  if (record.year !== taxYear - 1) throw new Error(`The record covers ${record.year}; tax year ${taxYear} needs the record from ${taxYear - 1}. Roll it forward one year at a time.`)
  const form8606 = {}, rothFiveYearsMet = {}, notes = []
  for (const who of PEOPLE) {
    const p = record.people?.[who]
    if (!p) continue
    const conv = p.rothConversions || []
    const recent = Object.fromEntries(conv.filter(c => c.year >= taxYear - 4).map(c => [String(c.year), { taxable: num(c.taxable), nontaxable: num(c.nontaxable) }]))
    const recentSum = {}
    for (const c of conv.filter(c => c.year >= taxYear - 4)) {   // two entries for one year (a conversion and a plan rollover) add up
      const r = recentSum[c.year] ??= { taxable: 0, nontaxable: 0 }
      r.taxable = c2(r.taxable + num(c.taxable)); r.nontaxable = c2(r.nontaxable + num(c.nontaxable))
    }
    form8606[who] = {
      priorBasis: c2(num(p.traditionalBasis)),
      rothContributionBasis: c2(num(p.rothContributionBasis) + num(thisYear[who]?.rothContributions)),
      rothConversionBasisPrior: c2(conv.reduce((s, c) => s + num(c.taxable) + num(c.nontaxable), 0)),
      hadRecentConversions: Object.keys(recent).length > 0,
      ...(Object.keys(recent).length ? { recentConversions: Object.fromEntries(Object.entries(recentSum).map(([y, v]) => [String(y), v])) } : {}),
    }
    const first = [p.firstRothYear, num(thisYear[who]?.rothContributions) > 0 ? taxYear : null].filter(x => Number.isInteger(x))
    rothFiveYearsMet[who] = first.length ? Math.min(...first) <= taxYear - 5 : false
    notes.push(`${who}: traditional basis ${form8606[who].priorBasis}, Roth contribution basis ${form8606[who].rothContributionBasis}, Roth conversion basis ${form8606[who].rothConversionBasisPrior}` +
      (Object.keys(recent).length ? ` (from ${Object.keys(recent).join(', ')} still inside the five-year window)` : ''))
  }
  return { form8606, rothFiveYearsMet, notes }
}

/** Walk `amount` over the conversion layers oldest first, taxed part before untaxed part. Returns what is left and what was used. */
export function takeFromConversions(conversions, amount) {
  let left = amount
  const after = [], used = []
  for (const c of conversions) {
    const t = Math.min(left, num(c.taxable)); left = c2(left - t)
    const n = Math.min(left, num(c.nontaxable)); left = c2(left - n)
    if (t || n) used.push({ year: c.year, taxable: c2(t), nontaxable: c2(n) })
    const rest = { year: c.year, taxable: c2(num(c.taxable) - t), nontaxable: c2(num(c.nontaxable) - n) }
    if (rest.taxable > 0 || rest.nontaxable > 0) after.push(rest)
  }
  return { after, used, unexplained: c2(left) }
}

/**
 * Next year's record from this year's checked return.
 * out: the result of evaluate() for this year (its fact() reads Form 8606 lines); thisYear: { you: { rothContributions, nondeductibleContributions } }
 * nondeductibleContributions is only needed for a person with no traditional IRA payout (Form 8606 Part I alone; line 14 = line 3).
 */
export function rollForward(record, out, taxYear, thisYear = {}) {
  if (record) checkRecord(record)
  if (record && record.year !== taxYear - 1) throw new Error(`The record covers ${record.year}; it can only be rolled into ${record.year + 1}.`)
  const next = { year: taxYear, people: {} }, steps = []
  const f = p => out.fact(p)
  for (const who of PEOPLE) {
    const W = who === 'you' ? 'You' : 'Spouse'
    const prev = record?.people?.[who] || emptyPerson()
    const ty = thisYear[who] || {}
    const used8606 = f(`/form8606${W}Line9`) > 0   // Part I/II ran (a traditional IRA payout or conversion)
    if (!record?.people?.[who] && !used8606 && !(f(`/form8606${W}Line19`) > 0) && !num(ty.rothContributions) && !num(ty.nondeductibleContributions)) continue
    const p = emptyPerson()
    // traditional: line 14, or line 3 (= line 1 + line 2) when there was no payout
    if (used8606) {
      p.traditionalBasis = c2(f(`/form8606${W}Line14`))
      steps.push(`${who}: traditional basis = Form 8606 line 14 = ${p.traditionalBasis}`)
    } else {
      p.traditionalBasis = c2(num(prev.traditionalBasis) + num(ty.nondeductibleContributions))
      steps.push(`${who}: no traditional IRA payout; basis = ${num(prev.traditionalBasis)} + this year's nondeductible contributions ${num(ty.nondeductibleContributions)} (Form 8606 line 3)`)
    }
    // Roth: add this year's conversion layer, then take this year's Part III payouts out (contributions first, then oldest conversions)
    const conv = [...(prev.rothConversions || []).map(c => ({ ...c }))]
    const t = c2(num(f(`/form8606${W}Line18`)) + num(f(`/form8606${W}PlanRothTaxable`)))
    const n = c2(num(f(`/form8606${W}Line11`)) + num(f(`/form8606${W}PlanRothNontaxable`)))
    if (t > 0 || n > 0) { conv.push({ year: taxYear, taxable: t, nontaxable: n }); steps.push(`${who}: ${taxYear} conversions and plan rollovers to a Roth IRA: ${t} taxed (line 18), ${n} not taxed (line 17)`) }
    const contribBasis = c2(num(prev.rothContributionBasis) + num(ty.rothContributions))
    const l19 = num(f(`/form8606${W}Line19`))
    if (l19 > 0) {
      const l22 = num(f(`/form8606${W}Line22`)), l23 = num(f(`/form8606${W}Line23`))
      if (Math.abs(l22 - contribBasis) > 0.005) steps.push(`${who}: note: line 22 on the return (${l22}) differs from the record plus this year's contributions (${contribBasis}); the return's number is used`)
      p.rothContributionBasis = c2(Math.max(l22 - l19, 0))
      const took = takeFromConversions(conv, l23)
      p.rothConversions = took.after
      steps.push(`${who}: Roth payouts on line 19 ${l19}: ${c2(Math.min(l19, l22))} from contributions (line 22 left: ${p.rothContributionBasis})` +
        (took.used.length ? `, then from conversions ${took.used.map(u => `${u.year} (${u.taxable} taxed, ${u.nontaxable} not)`).join(', ')}` : '') +
        (took.unexplained > 0 ? `, then ${took.unexplained} of earnings (taxable, line 25c)` : ''))
    } else {
      p.rothContributionBasis = contribBasis
      p.rothConversions = conv
    }
    const startedRoth = num(ty.rothContributions) > 0 || t > 0 || n > 0
    p.firstRothYear = [prev.firstRothYear, startedRoth ? taxYear : null].filter(x => Number.isInteger(x)).reduce((a, b) => Math.min(a, b), Infinity)
    if (p.firstRothYear === Infinity) p.firstRothYear = null
    next.people[who] = p
  }
  return { record: next, steps }
}

/** Plain-language summary of a record, for the filer. */
export function describeRecord(rec, taxYear) {
  const rows = []
  for (const [who, p] of Object.entries(rec.people || {})) {
    const conv = p.rothConversions || []
    rows.push({
      person: who,
      traditional_ira_after_tax_basis: p.traditionalBasis,
      roth_contributions_not_yet_withdrawn: p.rothContributionBasis,
      roth_conversions_not_yet_withdrawn: conv.reduce((s, c) => c2(s + num(c.taxable) + num(c.nontaxable)), 0),
      conversions_still_in_five_year_window: conv.filter(c => c.year >= taxYear - 3).map(c => ({ year: c.year, taxed_part: c.taxable, untaxed_part: c.nontaxable, window_ends: `December 31, ${c.year + 4}` })),
      roth_five_year_clock_started: p.firstRothYear,
      qualified_roth_payouts_possible_from: p.firstRothYear ? `January 1, ${p.firstRothYear + 5} (and age 59½, disability or death)` : 'no Roth contribution or conversion recorded',
    })
  }
  return rows
}
