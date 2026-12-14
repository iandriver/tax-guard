// Checks on the numbers typed in, before any line is figured.
//
// impossible: the form itself can't print this (one box is defined as part of another, or a
//   box is defined as a difference). It's a typing slip or an altered number. The filler refuses.
// unusual: possible but rare (over-withholding, withholding above income). The filer must
//   confirm each one by id (confirmedUnusual) before the filler runs; the receipt records it.
//
// These catch slips and casual changes. They can't catch a consistent lie (a W-2 typed with
// every box lowered in proportion): only the issuer's own data file (tax_import_forms) can.

const WAGE_BASE = { 2025: 176100, 2026: 184500 }   // same amounts as Schedule SE line 9 (rule se.lines)
const BACKUP_RATE = 0.24

const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : 0)
const usd = v => `$${num(v).toLocaleString('en-US', { maximumFractionDigits: 2 })}`

export function checkInputs(input, taxYear = 2026) {
  const impossible = [], unusual = []
  const bad = (where, problem) => impossible.push({ where, problem })
  const odd = (id, where, note) => unusual.push({ id, where, note })
  const neg = (where, obj, keys) => { for (const k of keys) if (num(obj[k]) < 0) bad(`${where}.${k}`, `${k} is negative; this form never prints a negative amount there`) }

  ;(input.w2s || []).forEach((w, i) => {
    const at = `w2s[${i}]`, base = WAGE_BASE[taxYear] ?? WAGE_BASE[2026]
    neg(at, w, ['box1', 'box2', 'box3', 'box4', 'box5', 'box6', 'box7', 'box8', 'box10', 'box11'])
    if (num(w.box3) + num(w.box7) > base + 0.5) bad(`${at}.box3`, `Boxes 3 + 7 (${usd(num(w.box3) + num(w.box7))}) exceed the ${taxYear} social security wage base of ${usd(base)}; an employer can't report more`)
    if (num(w.box2) > num(w.box1) && num(w.box2) > 0) odd(`${at}.box2>box1`, at, `Federal tax withheld (${usd(w.box2)}) is more than box 1 wages (${usd(num(w.box1))}). Possible with large pre-tax deferrals, but confirm against the W-2.`)
    const ss = (num(w.box3) + num(w.box7)) * 0.062
    if (num(w.box4) > ss + 1) odd(`${at}.box4`, at, `Social security tax withheld (${usd(w.box4)}) is more than 6.2% of boxes 3 + 7 (${usd(ss)}). The employer should refund the extra; it is not a credit on the return.`)
    const med = num(w.box5) * 0.0145 + Math.max(0, num(w.box5) - 200000) * 0.009
    if (w.box6 !== undefined && w.box5 !== undefined && Math.abs(num(w.box6) - med) > Math.max(1, med * 0.02)) odd(`${at}.box6`, at, `Medicare tax withheld (${usd(num(w.box6))}) is not 1.45% of box 5 (plus 0.9% over $200,000): expected about ${usd(med)}. Confirm against the W-2.`)
  })

  ;(input.dependents || []).forEach((d, i) => {
    const at = `dependents[${i}]`
    neg(at, d, ['grossIncome', 'careExpenses'])
    if (num(d.careExpenses) > 0 && d.age >= 13 && d.disabled !== true) odd(`${at}.careExpenses`, at, `Care expenses for someone aged ${d.age}: the child care credit counts them only for a child under 13 or a disabled person. Confirm the age and the expenses.`)
  })

  ;(input.interest || []).forEach((f, i) => {
    const at = `interest[${i}]`
    neg(at, f, ['box1', 'box2', 'box3', 'box4', 'box6', 'box8', 'box9', 'box10', 'box11', 'box12', 'box13'])
    if (num(f.box9) > num(f.box8)) bad(`${at}.box9`, 'Box 9 (private activity bond interest) is part of box 8 (tax-exempt interest), so it can\'t be larger')
    const income = num(f.box1) + num(f.box3)
    if (num(f.box4) > income * BACKUP_RATE + 1) odd(`${at}.box4`, at, `Federal tax withheld (${usd(f.box4)}) is more than 24% backup withholding on boxes 1 + 3. Confirm against the form.`)
  })

  ;(input.dividends || []).forEach((f, i) => {
    const at = `dividends[${i}]`
    neg(at, f, ['box1a', 'box1b', 'box2a', 'box2b', 'box2c', 'box2d', 'box2e', 'box2f', 'box3', 'box4', 'box5', 'box6', 'box7', 'box12', 'box13'])
    if (num(f.box1b) > num(f.box1a)) bad(`${at}.box1b`, 'Box 1b (qualified dividends) is part of box 1a (ordinary dividends), so it can\'t be larger')
    if (num(f.box5) > num(f.box1a)) bad(`${at}.box5`, 'Box 5 (section 199A dividends) is part of box 1a, so it can\'t be larger')
    for (const b of ['2b', '2c', '2d', '2f']) if (num(f['box' + b]) > num(f.box2a)) bad(`${at}.box${b}`, `Box ${b} is part of box 2a (total capital gain distributions), so it can't be larger`)
    if (num(f.box13) > num(f.box12)) bad(`${at}.box13`, 'Box 13 (private activity bond dividends) is part of box 12 (exempt-interest dividends), so it can\'t be larger')
    const income = num(f.box1a) + num(f.box2a)
    if (num(f.box4) > income * BACKUP_RATE + 1) odd(`${at}.box4`, at, `Federal tax withheld (${usd(f.box4)}) is more than 24% backup withholding on boxes 1a + 2a. Confirm against the form.`)
  })

  ;(input.retirement || []).forEach((r, i) => {
    const at = `retirement[${i}]`
    neg(at, r, ['box1', 'box2a', 'box3', 'box4', 'box5'])
    if (num(r.box2a) > num(r.box1)) bad(`${at}.box2a`, 'Box 2a (taxable amount) can\'t be more than box 1 (gross distribution)')
    if (num(r.box4) > num(r.box1) && num(r.box4) > 0) odd(`${at}.box4`, at, `Federal tax withheld (${usd(r.box4)}) is more than the whole payout in box 1. Confirm against the form.`)
  })

  ;(input.socialSecurity || []).forEach((s, i) => {
    const at = `socialSecurity[${i}]`
    neg(at, s, ['box3', 'box4', 'box6', 'box10'])
    if (s.box5 !== undefined && (s.box3 !== undefined || s.box4 !== undefined) && Math.abs(num(s.box5) - (num(s.box3) - num(s.box4))) > 0.5)
      bad(`${at}.box5`, `Box 5 is defined as box 3 minus box 4 (${usd(num(s.box3) - num(s.box4))}), but ${usd(num(s.box5))} was entered`)
    const wh = num(s.box6) + num(s.box10)
    if (wh > Math.max(0, num(s.box5)) && wh > 0) odd(`${at}.withholding`, at, `Tax withheld (${usd(wh)}) is more than net benefits (box 5). Confirm against the form.`)
  })

  ;(input.sales || []).forEach((s, i) => {
    const at = `sales[${i}]`
    neg(at, s, ['proceeds', 'basis', 'washSale', 'washSaleFound', 'washBasisAdded', 'marketDiscount', 'withholding'])
  })

  // Layer 12: 1099-MISC, 1099-K, 1099-SA, HSAs
  const HSA_MAX = { 2025: 8550 + 1000, 2026: 8750 + 1000 }
  ;(input.misc || []).forEach((f, i) => {
    const at = `misc[${i}]`
    neg(at, f, ['box1', 'box2', 'box3', 'box4', 'box5', 'box6', 'box8', 'box9', 'box10', 'box11', 'box12', 'box13a', 'box14', 'box15'])
    for (const b of ['box13a', 'box14']) if (num(f[b]) > num(f.box3)) bad(`${at}.${b}`, `${b === 'box13a' ? 'Box 13a tips' : 'Box 14 overtime'} is included in box 3, so it can't be larger`)
    const income = ['box1', 'box2', 'box3', 'box5', 'box6', 'box8', 'box10'].reduce((t, b) => t + num(f[b]), 0)
    if (num(f.box4) > 0 && num(f.box4) > income) odd(`${at}.box4`, at, `Withholding ${usd(f.box4)} is more than the income on this form; check box 4`)
  })
  ;(input.k1099 || []).forEach((f, i) => {
    const at = `k1099[${i}]`
    neg(at, f, ['box1a', 'box1c', 'box4', 'errorPart', 'personalLossPart', 'personalGainPart', 'otherPart'])
    const parts = num(f.errorPart) + num(f.personalLossPart) + num(f.personalGainPart) + num(f.otherPart)
    if (parts > num(f.box1a)) bad(at, `The parts (${usd(parts)}) add up to more than box 1a (${usd(f.box1a)})`)
    if (num(f.box1c) > num(f.box1a)) bad(`${at}.box1c`, 'Box 1c tips are included in box 1a, so they can\'t be larger')
    if (num(f.box4) > 0) odd(`${at}.box4`, at, `Backup withholding ${usd(f.box4)} on a 1099-K usually means the filer's TIN was missing or wrong; confirm the amount`)
  })
  ;(input.sa1099 || []).forEach((f, i) => {
    const at = `sa1099[${i}]`
    neg(at, f, ['box1', 'box2'])
    if (num(f.box2) > num(f.box1)) bad(`${at}.box2`, 'Box 2 earnings are included in box 1, so they can\'t be larger')
    if (num(f.box2) > 0 && String(f.code) !== '2') odd(`${at}.box2`, at, 'Box 2 (earnings on excess contributions) usually comes with code 2; check box 3')
  })
  ;(input.hsa || []).forEach((h, i) => {
    const at = `hsa[${i}]`
    neg(at, h, ['contributions', 'rolledOver', 'fundingDistribution', 'archerMsaContributions', 'familyLimitShare', 'qualifiedMedicalExpenses', 'exceptedAmount'])
    if (num(h.monthsSelfOnly) + num(h.monthsFamily) > 12) bad(at, 'monthsSelfOnly + monthsFamily is more than 12')
    const max = HSA_MAX[taxYear] ?? HSA_MAX[2026]
    if (num(h.contributions) > max) odd(`${at}.contributions`, at, `Contributions of ${usd(h.contributions)} are more than anyone can put in an HSA for ${taxYear} (${usd(max)}); check line 2 and leave out employer and payroll money`)
  })

  // Every amount on every form is checked for sign, not just the W-2 and 1099 boxes above: a negative gross
  // receipts or supplies figure would quietly lower or raise income. Only these fields can be negative.
  const MAY_BE_NEGATIVE = new Set(['socialSecurity.box5', 'gambling.netGain', 'section1256.netGain', 'netGain', 'adjustedGrossIncome', 'form1040Line8',
    'prior2025Line15', 'priorYearLine15', 'prior2025SchedDLine7', 'priorYearSchedDLine7', 'prior2025SchedDLine15', 'priorYearSchedDLine15'])
  const flagged = new Set(impossible.map(x => x.where))
  const walk = (v, where, key, list) => {
    if (Array.isArray(v)) return v.forEach((x, i) => walk(x, `${where}[${i}]`, key, list ?? key))
    if (v && typeof v === 'object') return Object.entries(v).forEach(([k, x]) => walk(x, where ? `${where}.${k}` : k, k, list))
    if (typeof v === 'number' && v < 0 && !MAY_BE_NEGATIVE.has(key) && !MAY_BE_NEGATIVE.has(`${list}.${key}`) && !flagged.has(where))
      bad(where, `${key} is negative; enter amounts as printed, without a minus sign (only gains or losses, net benefits and last year's Schedule D lines can be negative)`)
  }
  for (const [k, v] of Object.entries(input)) if (!['sources', 'confirmedUnusual', 'proposed', 'taxYear'].includes(k)) walk(v, k, k)
  // Last year's capital loss carryover lines are losses, so they are zero or below.
  for (const k of ['prior2025SchedDLine21', 'priorYearSchedDLine21']) {
    const v = input.answers?.[k]
    if (typeof v === 'number' && v > 0) bad(`answers.${k}`, `Schedule D line 21 is a loss (zero or below); ${usd(v)} was entered as positive. Enter it as a negative number, as printed in parentheses.`)
  }
  for (const k of ['prior2025Line15', 'priorYearLine15']) {
    const v = input.answers?.[k], l21 = input.answers?.[k.replace('Line15', 'SchedDLine21')]
    if (typeof v === 'number' && typeof l21 === 'number' && v === -l21 && v > 0) odd(`answers.${k}`, `answers.${k}`, `Last year's line 15 equals the carryover loss with the sign flipped; check you didn't copy line 21 into line 15.`)
  }
  // A form with no amounts at all, or a W-2 without box 1, counts as $0: ask instead of assuming.
  for (const [list, items] of Object.entries(input)) {
    if (!Array.isArray(items) || ['sources', 'confirmedUnusual', 'dependents'].includes(list)) continue
    items.forEach((item, j) => {
      if (!item || typeof item !== 'object') return
      const nums = JSON.stringify(item).match(/:-?\d/g)
      if (!nums) odd(`empty.${list}[${j}]`, `${list}[${j}]`, `This entry has no amounts, so it adds nothing. If the form has amounts, enter them; if it's truly blank, confirm.`)
      else if (list === 'w2s' && item.box1 === undefined) odd(`w2s[${j}].box1missing`, `w2s[${j}]`, 'No box 1 was entered, so wages count as $0. Enter box 1 from the W-2, or confirm it is blank.')
    })
  }

  // The same form entered twice (for example imported from the issuer's file and also typed from the PDF)
  // doubles that income and passes every other check. Entries are compared on their amounts and yes/no boxes
  // only, so a payer name spelled two ways doesn't hide the repeat. Two real forms with identical amounts are
  // possible (two identical sales on one day), so this asks the filer rather than refusing.
  const canon = v => Array.isArray(v) ? `[${v.map(canon).join(',')}]`
    : v && typeof v === 'object' ? `{${Object.keys(v).sort().filter(k => typeof v[k] !== 'string' || k === 'code' || k === 'codes').map(k => `${k}:${canon(v[k])}`).join(',')}}`
    : JSON.stringify(v)
  const hasAmount = v => Array.isArray(v) ? v.some(hasAmount) : v && typeof v === 'object' ? Object.values(v).some(hasAmount) : typeof v === 'number' && v !== 0
  for (const [list, items] of Object.entries(input)) {
    if (!Array.isArray(items) || list === 'sources' || list === 'confirmedUnusual') continue
    const seen = new Map()
    items.forEach((item, j) => {
      if (!item || typeof item !== 'object' || !hasAmount(item)) return
      const key = canon(item)
      if (seen.has(key)) odd(`duplicate.${list}[${j}]`, `${list}[${j}]`, `Every amount matches ${list}[${seen.get(key)}]. If this is the same form entered twice (imported and also typed, or listed twice), remove one: as it stands the income is counted twice. Confirm only if the filer has two separate forms with identical amounts.`)
      else seen.set(key, j)
    })
  }

  const confirmed = new Set(input.confirmedUnusual || [])
  return {
    impossible,
    unusual: unusual.map(u => ({ ...u, confirmed: confirmed.has(u.id) })),
    unknown_confirmations: [...confirmed].filter(id => !unusual.some(u => u.id === id)),
  }
}

export const INPUT_CHECKS_HOW_TO_USE = 'impossible: a number the form itself cannot print. Re-read that box with the filer; do not change other numbers to make it fit. unusual: possible but rare. Show the note to the filer and ask them to compare with the paper form. Only if they confirm, pass the id in confirmedUnusual. Never confirm on the filer\'s behalf. The form filler refuses while anything is impossible or unconfirmed.'
