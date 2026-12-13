// Prediction-market event contracts (Kalshi, Polymarket, Robinhood and similar): the IRS has not said how
// they are taxed. This module never picks a treatment. It figures the same year three ways with the
// checked engine and shows the results side by side, with the rule each reading relies on.
//
//   capital   - capital assets: Form 8949 (box C / F, no 1099-B) and Schedule D
//   s1256     - section 1256 contracts: Form 6781, 40% short-term / 60% long-term
//   gambling  - wagers: winnings in full on Schedule 1 line 8b, losses on Schedule A (itemizers only;
//               from 2026, only 90% of losses)
import fs from 'node:fs'

const ENG = {}
async function eng(y) { const spec = `./engine.mjs?year=${y}`; return ENG[y] ??= await import(spec) }   // a variable keeps bundlers from rewriting the import

export const TREATMENTS = {
  capital: { name: 'Capital gain or loss', forms: 'Form 8949 (box C or F) and Schedule D', rules: ['pm.no_guidance', 'schedD.loss_limit'] },
  s1256: { name: 'Section 1256 contract (60/40)', forms: 'Form 6781 and Schedule D lines 4 and 11; consider Form 8275', rules: ['s1256.definition', 's1256.sixty_forty', 'pm.disclosure'] },
  gambling: { name: 'Gambling (wagers)', forms: 'Schedule 1 line 8b and Schedule A', rules: ['gamb.winnings_income', 'gamb.no_netting', 'gamb.loss_limit', 'gamb.records'] },
}

const num = v => (v === undefined || v === null || v === '' ? 0 : Number(v))

/**
 * contracts: {
 *   wins:    total profit on contracts that made money (positive), fees included
 *   losses:  total loss on contracts that lost money (positive), fees included
 *   longTerm: { wins, losses }  part of the above held more than one year (capital reading only; default 0)
 *   openAtYearEnd: gain (+) or loss (-) on contracts still open on December 31 at their year-end value
 *                  (only the section 1256 reading counts it this year)
 * }
 */
export function checkContracts(c) {
  const errs = []
  for (const k of ['wins', 'losses']) if (!(num(c?.[k]) >= 0)) errs.push(`contracts.${k} must be a total of 0 or more`)
  for (const k of ['wins', 'losses']) if (num(c?.longTerm?.[k]) > num(c?.[k])) errs.push(`contracts.longTerm.${k} can't be more than contracts.${k}`)
  if (errs.length) throw new Error(errs.join('; '))
}

function withTreatment(base, c, t) {
  const inp = structuredClone(base)
  const lw = num(c.longTerm?.wins), ll = num(c.longTerm?.losses)
  const sw = num(c.wins) - lw, sl = num(c.losses) - ll
  if (t === 'capital') {
    const rows = []
    const row = (term, gain, loss) => {
      if (gain > 0) rows.push({ description: `Event contracts that gained (${term}-term)`, form: 'noneSecurity', term, proceeds: gain, basis: 0 })
      if (loss > 0) rows.push({ description: `Event contracts that lost (${term}-term)`, form: 'noneSecurity', term, proceeds: 0, basis: loss })
    }
    row('short', sw, sl); row('long', lw, ll)
    inp.sales = [...(inp.sales || []), ...rows]
  } else if (t === 's1256') {
    inp.form6781 = { ...(inp.form6781 || {}), netGain: num(inp.form6781?.netGain) + num(c.wins) - num(c.losses) + num(c.openAtYearEnd) }
  } else if (t === 'gambling') {
    inp.gambling = { winnings: num(inp.gambling?.winnings) + num(c.wins), losses: num(inp.gambling?.losses) + num(c.losses) }
  }
  return inp
}

const pick = (o) => ({
  agi: o.fact('/adjustedGrossIncome'),
  capitalGainLine7a: o.fact('/form1040Line7a'),
  gamblingWinningsSchedule1Line8b: o.fact('/schedule1Line8b'),
  deductionLine12e: o.fact('/form1040Line12e'),
  itemizes: o.fact('/itemizes'),
  gamblingLossesDeducted: o.fact('/itemizes') ? o.fact('/scheduleAGamblingLosses') : 0,
  taxableIncomeLine15: o.fact('/form1040Line15'),
  taxLine16: o.fact('/form1040Line16'),
  capitalLossCarriedForward: o.fact('/scheduleDLossCarriedTo2027') || 0,
})

export async function compareTreatments(base, contracts, { taxYear = 2026 } = {}) {
  checkContracts(contracts)
  const E = await eng(taxYear)
  const b = E.evaluate(base)
  if (b.questions.length) {
    const e = new Error(`Answer the checker's questions for the rest of the return first (${b.questions.length} left). First: ${b.questions[0].question}`)
    e.questions = b.questions; throw e
  }
  const typedAgi = base.answers?.hasOtherIncomeOrAdjustments === true
  const baseNums = pick(b)
  const results = {}
  for (const t of Object.keys(TREATMENTS)) {
    let inp = withTreatment(base, contracts, t)
    let o = E.evaluate(inp)
    if (typedAgi) {   // AGI is typed (other income): add what this reading changes on lines 7a and 8
      const delta = (o.fact('/form1040Line7a') ?? 0) - (b.fact('/form1040Line7a') ?? 0) + (o.fact('/schedule1Line8b') ?? 0) - (b.fact('/schedule1Line8b') ?? 0)
      inp = { ...inp, deductions: { ...inp.deductions, adjustedGrossIncome: num(base.deductions?.adjustedGrossIncome) + delta } }
      o = E.evaluate(inp)
    }
    const nums = pick(o)
    results[t] = {
      treatment: TREATMENTS[t].name, forms: TREATMENTS[t].forms, ...nums,
      taxChangeFromContracts: nums.taxLine16 === null || baseNums.taxLine16 === null ? null : nums.taxLine16 - baseNums.taxLine16,
      questions: o.questions.map(q => q.question), stops: o.stops.map(s => s.reason),
      citations: E.cite(TREATMENTS[t].rules),
    }
  }
  const net = num(contracts.wins) - num(contracts.losses)
  const warnings = []
  const g = results.gambling
  if (num(contracts.losses) > 0 && !g.itemizes) warnings.push(`Gambling reading: with the standard deduction, the $${num(contracts.losses).toLocaleString()} of losses reduce nothing, so all $${num(contracts.wins).toLocaleString()} of winnings are taxed even though the net is $${net.toLocaleString()}.`)
  if (taxYear >= 2026 && num(contracts.losses) > 0) warnings.push('Gambling reading, 2026 on: only 90% of losses count, and only up to winnings, so breaking even still leaves taxable income.')
  if (net < 0 && results.capital.capitalLossCarriedForward > 0) warnings.push(`Capital reading: a net capital loss over $3,000 ($1,500 married filing separately) carries forward; about $${results.capital.capitalLossCarriedForward.toLocaleString()} would carry to next year.`)
  if (net < 0) warnings.push('Gambling reading: a net loss is never deductible beyond winnings, and nothing carries forward.')
  if (net < 0) warnings.push('Section 1256 reading: a net section 1256 loss can be carried back to earlier years instead (Form 6781 box D, net section 1256 contracts loss election); not figured here.')
  if (num(contracts.openAtYearEnd) !== 0) warnings.push('Contracts open on December 31: only the section 1256 reading counts their year-end gain or loss now; the other readings count them when they close.')
  warnings.push('Whichever reading the filer picks, use it for every contract and every year, and keep the platform statements and trade history.')
  warnings.push('Nothing here includes the 3.8% net investment income tax or state tax, which can also differ between readings.')
  const taxes = Object.fromEntries(Object.entries(results).map(([k, r]) => [k, r.taxLine16]))
  const vals = Object.values(taxes).filter(v => v !== null)
  return {
    tax_year: taxYear,
    settled: false,
    summary: `The IRS has not said which reading applies. Same contracts, three readings: tax (line 16) ${Object.entries(results).map(([k, r]) => `${r.treatment} $${r.taxLine16?.toLocaleString() ?? '?'}`).join('; ')}. Spread: $${(Math.max(...vals) - Math.min(...vals)).toLocaleString()}.`,
    without_contracts: baseNums,
    contracts: { wins: num(contracts.wins), losses: num(contracts.losses), net, longTerm: contracts.longTerm || null, openAtYearEnd: num(contracts.openAtYearEnd) },
    agi_note: typedAgi ? 'AGI was typed (other income), so each reading adds its change on Form 1040 lines 7a and 8 to the AGI you typed. Type the AGI without the contracts.' : undefined,
    results, warnings,
    no_guidance: E.cite(['pm.no_guidance']),
    how_to_use: 'Show the filer all three readings with their tax and the rule each relies on. Do not recommend one as correct and do not pick one for them: the IRS has not decided. If they choose section 1256, mention Form 8275 disclosure. Once they choose, enter the contracts that way (sales rows, form6781.netGain, or gambling.winnings/losses) in tax1099_prepare. Suggest a tax professional when the spread is large.',
  }
}
