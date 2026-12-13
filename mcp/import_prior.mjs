// Start from last year's return: read a filed 2025 Form 1040 (and Schedules 1, 2, B, C, D, SE and Form 8606)
// from fillable IRS PDFs, and turn it into (1) the carryover numbers this tool asks for in 2026, (2) a list of
// forms to expect again, and (3) a baseline for comparing 2026 with 2025.
// Field-to-line map: mcp/prior2025_fields.json, built by tools/map_prior_fields.py from the pinned 2025 forms.
// Only mapped money fields, Schedule B payer names and the Schedule C business name are read: never names,
// SSNs, addresses or bank numbers. A flattened or scanned PDF is reported, not guessed at.
import fs from 'node:fs'
import path from 'node:path'
import { PDFDocument, PDFTextField } from 'pdf-lib'

const MAP = JSON.parse(fs.readFileSync(new URL('./prior2025_fields.json', import.meta.url)))
const FORM_NAMES = { 'f1040-2025': 'Form 1040', 'f1040s1-2025': 'Schedule 1', 'f1040s2-2025': 'Schedule 2', 'f1040sb-2025': 'Schedule B',
  'f1040sc-2025': 'Schedule C', 'f1040sd-2025': 'Schedule D', 'f1040sse-2025': 'Schedule SE', 'f8606-2025': 'Form 8606' }

/** "12,345." "(1,500)" "-1,500" "1500.00" -> number; blank -> undefined; anything else -> NaN */
export function money(s) {
  if (s === undefined || s === null) return undefined
  let t = String(s).trim().replace(/[$\s]/g, '')
  if (!t) return undefined
  const neg = /^\(.*\)$/.test(t) || t.startsWith('-')
  t = t.replace(/[(),-]/g, '').replace(/\.$/, '')
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return NaN
  return (neg ? -1 : 1) * Number(t)
}

/** Which 2025 form is this PDF? Compares its field names with each pinned form's. */
function identify(fieldNames, title) {
  if (title && /\b(19|20)\d\d\b/.test(title) && !/\b2025\b/.test(title)) return { form: null, why: `PDF title says "${title}", not a 2025 form` }
  const have = new Set(fieldNames)
  let best = null
  for (const [k, v] of Object.entries(MAP)) {
    const inter = v.fields.filter(n => have.has(n)).length
    const j = inter / (have.size + v.fields.length - inter)
    if (!best || j > best.j) best = { k, j }
  }
  return best && best.j >= 0.95 ? { form: best.k } : { form: null, why: `fields don't match any pinned 2025 form (best ${best ? FORM_NAMES[best.k] : 'none'} at ${Math.round((best?.j || 0) * 100)}%)` }
}

export async function readPriorForms(paths) {
  const found = [], notRead = []
  for (const p of paths) {
    const file = path.basename(p)
    let doc
    try { doc = await PDFDocument.load(fs.readFileSync(p), { ignoreEncryption: true, updateMetadata: false }) } catch (e) { notRead.push({ file, note: 'Not a readable PDF (it may be damaged, password-protected or not a PDF)' }); continue }
    const fields = doc.getForm().getFields()
    if (!fields.length) { notRead.push({ file, note: 'No form fields: this PDF was printed, flattened or scanned, so exact values cannot be read. Type the carryover numbers instead (see carryovers.how_to_find), or use a fillable copy.' }); continue }
    const id = identify(fields.map(f => f.getName()), doc.getTitle())
    if (!id.form) { notRead.push({ file, note: `Not recognized as a 2025 IRS form: ${id.why}` }); continue }
    const byName = Object.fromEntries(fields.filter(f => f instanceof PDFTextField).map(f => [f.getName(), f.getText()]))
    const m = MAP[id.form], lines = {}, bad = []
    for (const [line, name] of Object.entries(m.lines)) { const v = money(byName[name]); if (Number.isNaN(v)) bad.push(line); else if (v !== undefined) lines[line] = v }
    const f = { file, form: id.form, name: FORM_NAMES[id.form], lines }
    if (bad.length) f.unreadable_lines = bad
    if (id.form === 'f1040sb-2025') {
      const payers = list => list.map(([n, a]) => ({ payer: (byName[n] || '').trim(), amount: money(byName[a]) })).filter(x => x.payer)
      f.interestPayers = payers(m.interestPayers); f.dividendPayers = payers(m.dividendPayers)
    }
    if (id.form === 'f1040sc-2025') f.business = (byName[m.businessName] || byName[m.activity] || '').trim() || null
    found.push(f)
  }
  return { found, notRead }
}

/** Turn the 2025 forms into 2026 suggestions. Nothing here is applied automatically: the filer confirms each item. */
export async function importPriorReturn(paths) {
  const { found, notRead } = await readPriorForms(paths)
  const one = k => found.filter(f => f.form === k)
  const f1040 = one('f1040-2025')[0]?.lines, sd = one('f1040sd-2025')[0]?.lines, s1 = one('f1040s1-2025')[0]?.lines
  const attention = [], expected = [], answers = {}, suggested = {}
  if (found.length && !f1040) attention.push({ note: 'No 2025 Form 1040 among these files: carryovers that need line 15 and the expected-forms list are incomplete.' })

  // Capital loss carryover (2026 Schedule D lines 6 and 14 come from the 2025 return)
  if (sd) {
    const l16 = sd['16'], l21 = sd['21']
    const carry = l16 !== undefined && l16 < 0 && (l21 === undefined || l16 < l21)
    answers.hasCapitalLossCarryover = carry
    if (carry) Object.assign(answers, { prior2025Line15: f1040?.['15'], prior2025SchedDLine21: l21, prior2025SchedDLine7: sd['7'] ?? 0, prior2025SchedDLine15: sd['15'] ?? 0 })
    if (carry && f1040?.['15'] === undefined) attention.push({ note: 'A capital loss carries to 2026, and the carryover worksheet needs 2025 Form 1040 line 15: add the 2025 Form 1040.' })
  } else if (f1040 && f1040['7a'] < 0) attention.push({ note: `2025 line 7a was a loss (${f1040['7a']}): add the 2025 Schedule D to find the carryover.` })
  else if (f1040) answers.hasCapitalLossCarryover = false

  // IRA basis (2026 Form 8606 line 2 = 2025 line 14)
  const f8606 = one('f8606-2025')
  if (f8606.length) {
    suggested.form8606 = f8606.map(f => ({ file: f.file, line14_basis: f.lines['14'] ?? 0 }))
    attention.push({ note: f8606.length > 1 ? 'Two 2025 Forms 8606: ask whose each one is, then use each line 14 as that person\'s form8606.<you|spouse>.priorBasis.'
      : 'Ask whose 2025 Form 8606 this is; its line 14 is that person\'s form8606.<you|spouse>.priorBasis for 2026. Keep it even with no 2026 IRA activity.' })
    if (f8606.some(f => (f.lines['14'] ?? 0) > 0)) answers.iraBasisOrConversion = true
  }

  // Forms to expect again
  const exp = (form, why, from) => expected.push({ form, why, from })
  if (f1040) {
    const L = f1040
    if (L['1a'] > 0) exp('W-2', `wages of ${L['1a']} on 2025 line 1a`, '1040 line 1a')
    const sb = one('f1040sb-2025')[0]
    if (sb) { for (const x of sb.interestPayers) exp('1099-INT', `${x.payer} paid ${x.amount ?? '?'} of interest in 2025`, 'Schedule B line 1'); for (const x of sb.dividendPayers) exp('1099-DIV', `${x.payer} paid ${x.amount ?? '?'} of dividends in 2025`, 'Schedule B line 5') }
    else { if (L['2b'] > 0) exp('1099-INT', `taxable interest of ${L['2b']} on 2025 line 2b`, '1040 line 2b'); if (L['3b'] > 0) exp('1099-DIV', `dividends of ${L['3b']} on 2025 line 3b`, '1040 line 3b') }
    if (L['2a'] > 0) exp('1099-INT or 1099-DIV', `tax-exempt interest of ${L['2a']} on 2025 line 2a`, '1040 line 2a')
    if (L['4a'] > 0 || L['4b'] > 0) exp('1099-R (IRA)', `IRA payouts on 2025 line 4a/4b`, '1040 lines 4a, 4b')
    if (L['5a'] > 0 || L['5b'] > 0) exp('1099-R (pension or annuity)', `pension payouts on 2025 line 5a/5b`, '1040 lines 5a, 5b')
    if (L['6a'] > 0) exp('SSA-1099 or RRB-1099', `benefits of ${L['6a']} on 2025 line 6a`, '1040 line 6a')
    if (L['7a'] !== undefined && L['7a'] !== 0 || sd) exp('1099-B or 1099-DA', 'sales or capital gain distributions in 2025', '1040 line 7a / Schedule D')
    if (L['25b'] > 0) exp('a 1099 with withholding', `1099 withholding of ${L['25b']} on 2025 line 25b`, '1040 line 25b')
    if (L['36'] > 0) attention.push({ note: `2025 line 36 applied ${L['36']} of the refund to 2026 estimated tax: it counts as a 2026 payment (2026 line 26), with any 1040-ES payments.` })
  }
  for (const c of one('f1040sc-2025')) exp('1099-NEC or 1099-K, and records of income with no form', `2025 Schedule C${c.business ? ` "${c.business}"` : ''}: line 1 receipts ${c.lines['1'] ?? '?'}, profit ${c.lines['31'] ?? '?'}`, 'Schedule C')
  if (one('f1040sc-2025').length) suggested.businesses = one('f1040sc-2025').map(c => ({ name: c.business || 'business from 2025', forProfit: undefined }))
  if (s1?.['7'] > 0) exp('1099-G', `unemployment of ${s1['7']} on 2025 Schedule 1 line 7`, 'Schedule 1 line 7')
  if (f1040?.['12e'] !== undefined && s1?.['1'] !== undefined) {} // state refund handled below
  if (f1040) attention.push({ note: 'If you itemized in 2025 and deducted state income tax, a 2026 state refund may be partly taxable (Schedule 1 line 1). That rule is not encoded: answer hasOtherIncomeOrAdjustments: true if it applies.' })

  // Baseline for comparing years. 2025 and 2026 swap lines 13a and 13b.
  const baseline = f1040 ? {
    agi_line11a: f1040['11a'], deduction_line12e: f1040['12e'], qbi_line13a: f1040['13a'], schedule1A_line13b: f1040['13b'],
    taxable_income_line15: f1040['15'], tax_line16: f1040['16'], total_tax_line24: f1040['24'], refund_line34: f1040['34'], owed_line37: f1040['37'],
    self_employment_tax: one('f1040s2-2025')[0]?.lines['4'],
    note: 'On the 2025 form, line 13a is the QBI deduction and line 13b is Schedule 1-A. On the 2026 form they swap: 13a is Schedule 1-A and 13b is QBI.',
  } : undefined
  for (const k of Object.keys(answers)) if (answers[k] === undefined) delete answers[k]
  // Filed 2025 lines, keyed by the checker's line names, for tax1099_check_answer with taxYear 2025.
  // The checker keeps 2026 names inside: 2025 line 13a (QBI) is form1040Line13b, 13b (Schedule 1-A) is form1040Line13a,
  // and 2025 Schedule 2 line 8 (10% early payout tax) is schedule2Line5.
  const proposed = {}
  const put = (lines, map) => { if (lines) for (const [from, to] of Object.entries(map)) if (typeof lines[from] === 'number') proposed[to] = lines[from] }
  put(f1040, Object.fromEntries(['1a', '1z', '2a', '2b', '3a', '3b', '4a', '4b', '5a', '5b', '6a', '6b', '7a', '8', '9', '10', '11a', '12e', '14', '15', '16', '25a', '25b']
    .map(l => [l, `form1040Line${l}`])))
  put(f1040, { '13a': 'form1040Line13b', '13b': 'form1040Line13a' })
  put(s1, { '3': 'schedule1Line3', '15': 'schedule1Line15' })
  put(one('f1040s2-2025')[0]?.lines, { '4': 'schedule2Line4', '11': 'schedule2Line11' })
  return {
    read_from_2025: found.map(f => ({ file: f.file, form: f.name, lines_read: Object.keys(f.lines).length, ...(f.unreadable_lines ? { unreadable_lines: f.unreadable_lines } : {}) })),
    not_read: notRead,
    carryovers: { answers, ...suggested,
      how_to_find: 'By hand: 2025 Form 1040 line 15, Schedule D lines 7, 15, 16 and 21, Form 8606 line 14 (each spouse), and Form 1040 line 36.' },
    expected_2026_forms: expected,
    baseline_2025: baseline,
    check_2025: Object.keys(proposed).length ? { taxYear: 2025, proposed, how_to_use: 'To look for mistakes on the filed 2025 return: collect the same 2025 forms (W-2s, 1099s, 1098s, SSA-1099) and answers, then call tax1099_check_answer with taxYear 2025 and these as proposed. A disagree is a lead to check, and maybe a reason to amend; lines that include items this tool does not cover will disagree for that reason alone.' } : undefined,
    needs_attention: attention,
  }
}
