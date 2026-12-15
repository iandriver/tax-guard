// Fill the 2025 IRS forms from the same input the checker takes.
//
// Rules this file keeps:
//  - It writes only amount lines the checker figured (or that the form says to copy from such a line).
//  - It never writes names, SSNs, addresses, bank numbers or signatures: those fields are not in the map.
//  - A line the checker can't figure stays blank, and the explain page says why.
//  - It refuses while the checker still has questions, while an input is impossible (input_checks.mjs),
//    while an unusual input is unconfirmed, or while an imported item changed after it was read.
//  - It writes filing_receipt.json beside the forms: inputs, where each came from, and a SHA-256
//    fingerprint of every file, so later edits show up (verifyFilled).
// The filer reviews, adds what's missing, and signs. Nothing here e-files.
import fs from 'node:fs'
import { prepareOutDir, writePrivate } from './privacy.mjs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { PDFDocument } from 'pdf-lib'
import { checkInputs } from './input_checks.mjs'
import { trace, changedAfterImport, sha256, canonical, TOOL } from './provenance.mjs'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const MAP = JSON.parse(fs.readFileSync(path.join(ROOT, 'mcp', 'fill2025_fields.json'), 'utf8'))
const PRIOR = JSON.parse(fs.readFileSync(path.join(ROOT, 'mcp', 'prior2025_fields.json'), 'utf8'))
const MANIFEST = JSON.parse(fs.readFileSync(path.join(ROOT, 'irs_sources', 'manifest.json'), 'utf8'))
const E = await import('./engine.mjs?year=2025')

// Whole dollars, the way the 1040 instructions allow: drop under 50 cents, round 50-99 cents up.
export const dollars = v => Math.sign(v) * Math.floor(Math.abs(v) + 0.5)
const fmt = (v, paren = false) => {
  const d = dollars(v); const s = Math.abs(d).toLocaleString('en-US')
  return d < 0 || (paren && d > 0) ? `(${s})` : s
}

// A line: [line, how] where how is a fact path, or { calc(F), from } for a copy or a sum the form prints,
// or { blank: reason } for a line the filer must fill.
const fact = (p, from) => ({ p, from })
const calc = (fn, from) => ({ calc: fn, from })
const blank = reason => ({ blank: reason })
const sum = (...vals) => vals.some(v => v === null || v === undefined) ? null : vals.reduce((a, b) => a + b, 0)
const pos = v => (v === null || v === undefined ? null : v)

const OTHER_SCH1 = 'Other income and adjustments are not itemized by this tool: copy them from your records'
const OTHER_WH = 'You have other income forms this tool does not read (such as 1099-G): add their withholding to the 1099 withholding the checker found'
const CREDITS = 'Only the child tax credit, credit for other dependents, child care and education credits are figured; other credits stop the checker'
// Lines 19-22 are figured only when a family credit applies (the other credits are not encoded). Lines 17-18 carry the AMT (Form 6251).
const hasCredits = F => nz(F('/schedule8812Line8')) || nz(F('/form2441Line9a')) || nz(F('/form8863Needed'))

function f1040(F, input) {
  return [
    ['1a', fact('/form1040Line1a')],
    ['1e', fact('/form1040Line1e')],
    ['1z', fact('/form1040Line1z')],
    ['2a', fact('/form1040Line2a')],
    ['2b', fact('/form1040Line2b')],
    ['3a', fact('/form1040Line3a')],
    ['3b', fact('/form1040Line3b')],
    ['4a', fact('/form1040Line4a')],
    ['4b', fact('/form1040Line4b')],
    ['5a', fact('/form1040Line5a')],
    ['5b', fact('/form1040Line5b')],
    ['6a', fact('/form1040Line6a')],
    ['6b', fact('/form1040Line6b')],
    ['7a', fact('/form1040Line7a')],
    ['8', fact('/form1040Line8')],
    ['9', fact('/form1040Line9')],
    ['10', fact('/form1040Line10')],
    ['11a', F('/form1040Line11a') !== null ? fact('/form1040Line11a') : fact('/adjustedGrossIncome', 'the AGI you entered')],
    ['11b', calc(F => F('/form1040Line11a') ?? F('/adjustedGrossIncome'), 'copy of line 11a')],
    ['12e', fact('/form1040Line12e')],
    ['13a', fact('/form1040Line13b')],   // 2025 line 13a is QBI; the graph keeps 2026's name
    ['13b', fact('/form1040Line13a')],   // 2025 line 13b is Schedule 1-A
    ['14', fact('/form1040Line14')],
    ['15', fact('/form1040Line15')],
    ['16', fact('/form1040Line16')],
    ...hasCredits(F) ? [['17', fact('/form1040Line17')], ['18', fact('/form1040Line18')], ['19', fact('/form1040Line19')], ['20', fact('/form1040Line20')],
      ['21', fact('/form1040Line21')], ['22', fact('/form1040Line22')]]
      : [['17', fact('/form1040Line17', 'Schedule 2 line 3: the alternative minimum tax (Form 6251 line 11)')],
         ['18', fact('/form1040Line18')], ['19', blank(CREDITS)], ['20', blank(CREDITS)], ['21', blank(CREDITS)], ['22', blank('Needs lines 18 and 21')]],
    ['23', blank('Schedule 2 line 21 is only partly figured (net investment income tax and others are not): see Schedule 2')],
    ['24', blank('Needs lines 22 and 23')],
    ['25a', fact('/form1040Line25a')],
    // 25b counts only the 1099s the checker was given. With other income (1099-G, 1099-MISC, ...) there may be more
    // withholding, so leave 25b and 25d to the filer rather than understate them (found on a real 2025 return).
    ['25b', F('/hasOtherIncomeOrAdjustments') ? blank(OTHER_WH) : fact('/form1040Line25b')],
    ['25c', fact('/form1040Line25c')],
    ['25d', F('/hasOtherIncomeOrAdjustments') ? blank('Needs line 25b') : calc(F => sum(F('/form1040Line25a'), F('/form1040Line25b'), F('/form1040Line25c')), 'lines 25a + 25b + 25c')],
    ['26', blank('Estimated tax payments and amounts applied from 2024 are not in the input')],
    ['27a', fact('/form1040Line27a')],
    ['28', fact('/form1040Line28')],
    ['29', fact('/form1040Line29')],
  ]
}

const sch1 = F => {
  const only = F('/hasOtherIncomeOrAdjustments') === false
  const part = (l, what) => blank(`${OTHER_SCH1}. The part from your ${what} is ${fmt(F('/schedule1Line' + l) ?? 0)}; add the rest`)
  return [
    ['3', fact('/schedule1Line3')],
    ['8b', fact('/schedule1Line8b')],
    ['8f', fact('/schedule1Line8f')],
    ['8i', fact('/schedule1Line8i')],
    ['8z', only ? fact('/schedule1Line8z', '1099-MISC other income (boxes 3 and 8) and earnings on excess HSA contributions withdrawn (1099-SA code 2 box 2); write the kind on the line') : part('8z', '1099-MISC and 1099-SA forms')],
    ['9', only ? calc(F => sum(F('/schedule1Line8b'), F('/schedule1Line8f'), F('/schedule1Line8i'), F('/schedule1Line8z')), 'lines 8b + 8f + 8i + 8z') : blank(OTHER_SCH1)],
    ['10', only ? calc(F => F('/form1040Line8'), 'copy of Form 1040 line 8') : blank(OTHER_SCH1)],
    ['13', fact('/schedule1Line13')],
    ['15', fact('/schedule1Line15')],
    ['18', fact('/schedule1Line18')],
    ['21', only ? fact('/schedule1Line21') : blank('Student loan interest: with other income or adjustments the AGI is typed, so figure line 21 with the worksheet in the Form 1040 instructions')],
    ['26', only ? calc(F => F('/form1040Line10'), 'copy of Form 1040 line 10') : blank(OTHER_SCH1)],
  ]
}

// The 1099-K entry space above Part I (no line number)
async function sch1Entry(pdf, form, { F, filled }) {
  const v = F('/schedule1Form1099KEntry')
  if (!nz(v)) return
  pdf.getForm().getTextField(MAP['f1040s1-2025'].form1099KEntry).setText(fmt(v))
  filled.push({ where: 'Schedule 1 1099-K entry space', value: dollars(v), from: describe('/schedule1Form1099KEntry'), fact: '/schedule1Form1099KEntry' })
}

// Form 8889, one per HSA owner. Part III (testing period) stops the checker, so lines 18-21 stay empty.
const f8889 = h => [
  ...['2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14a', '14b', '14c', '15', '16', '17b']
    .map(l => [l, calc(() => h['line' + l], `Form 8889 line ${l} as the checker figured it`)]),
]
const f8889Boxes = h => async (pdf, form, { filled }) => {
  const m = MAP['f8889-2025']; const f = pdf.getForm()
  if (h.line1) { f.getCheckBox(m.line1[h.line1]).check(); filled.push({ where: `${form.name} line 1`, value: h.line1, from: 'your months of self-only and family HDHP coverage' }) }
  if (h.line17a) { f.getCheckBox(m.line17a).check(); filled.push({ where: `${form.name} line 17a`, value: 'checked', from: 'you said part of line 16 meets an exception (age 65, disability or death)' }) }
}

// Schedule 1-A: the graph keeps 2026 line numbers; YMAP turns them into 2025's.
const S1A_INTERNAL = ['3', '5', '8', '9', '12', '13', '15', '20', '21', '25', '27', '29', '30', '33', '34', '36', '39', '40', '41', '42a', '42b', '43', '44']
const sch1a = () => S1A_INTERNAL.map(l => [E.YMAP?.lines?.schedule1A?.[l] ?? l, fact(`/schedule1ALine${l}`)])

const sch2 = () => [
  ['4', fact('/schedule2Line4')],
  ['17c', fact('/schedule2Line13c')],
  ['8', fact('/schedule2Line5')],
  ['11', fact('/schedule2Line11')],
  ['2', fact('/schedule2Line2', 'Form 6251 line 11')],
  ['3', calc(F => F('/schedule2Line2'), 'line 2 (line 1z premium tax credit repayment and others are not figured: they stop the checker)')],
  ['12', fact('/schedule2Line6', 'Form 8960 line 17')],
  ['21', blank('Not every other tax is figured: add the lines yourself')],
]

const sch3 = F => [
  ['1', fact('/schedule3Line1')],
  ['2', fact('/schedule3Line2')],
  ['3', fact('/schedule3Line3')],
  ['11', fact('/schedule3Line11')],
  ...hasCredits(F) ? [['8', fact('/schedule3Line8')]] : [['8', blank(CREDITS)]],
  ['15', blank('Other payments and refundable credits (Schedule 3 Part II) are not all figured: add line 11 to any others you have')],
]

// Schedule 8812 (same line numbers in 2025 and 2026). Lines 2a-2d (excluded foreign and Puerto Rico income) stop the checker, so they stay empty.
const s8812 = F => [
  ['1', calc(F => F('/adjustedGrossIncome'), 'Form 1040 line 11b')],
  ...['3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14', '16a', '16b', '17', '18a', '19', '20'].map(l => [l, fact(`/schedule8812Line${l}`)]),
  ...F('/schedule8812LinepartIIB') ? ['21', '22', '23', '24', '25', '26'].map(l => [l, fact(`/schedule8812Line${l}`)]) : [],
  ['27', fact('/schedule8812Line27')],
]

// Form 2441. Line 1 (care providers) and line 2 (qualifying persons) hold names and ID numbers: the filer writes them.
const f2441 = F => [
  ...nz(F('/form2441Line12')) ? ['12', '15', '16', '17', '18', '19', '20', '21', '25', '26', '27', '29', '30', '31'].map(l => [l, fact(`/form2441Line${l}`)])
    .concat([['23', calc(F => F('/form2441Line15'), 'line 15 (line 22 is 0)')], ['28', calc(F => F('/form2441Line25'), 'line 25 (line 24 is 0)')]]) : [],
  ...['3', '4', '5', '6', '7', '9a'].map(l => [l, fact(`/form2441Line${l}`)]),
  ['9c', calc(F => F('/form2441Line9a'), 'line 9a (line 9b, prior-year expenses, stops the checker)')],
  ['10', fact('/form2441Line10')],
  ['11', fact('/form2441Line11')],
]

const schA = (F, input) => {
  const d = input.deductions || {}
  return [
    ['1', fact('/scheduleALine1')],
    ['2', calc(F => F('/adjustedGrossIncome'), 'Form 1040 line 11b')],
    ['3', fact('/scheduleALine3')],
    ['4', fact('/scheduleALine4')],
    ['5a', fact('/scheduleALine5a')],
    ['5b', calc(() => d.realEstateTax ?? null, 'your real estate taxes')],
    ['5c', calc(() => d.personalPropertyTax ?? null, 'your personal property taxes')],
    ['5d', fact('/scheduleALine5d')],
    ['5e', fact('/scheduleALine5e')],
    ['6', blank('Other taxes are not covered')],
    ['7', fact('/scheduleALine7')],
    ['8a', fact('/scheduleALine8a')],
    ['8b', fact('/scheduleALine8b')],
    ['8c', fact('/scheduleALine8c')],
    ['8e', fact('/scheduleALine10', 'lines 8a through 8c')],
    ['10', fact('/scheduleALine10')],
    ['11', calc(() => d.cashGifts ?? null, 'your gifts by cash or check')],
    ['12', calc(() => d.noncashGifts ?? null, 'your gifts other than cash')],
    ['13', calc(() => d.charityCarryover ?? null, 'your carryover from 2024')],
    ['14', fact('/scheduleALine15')],
    ['16', fact('/scheduleAGamblingLosses', 'gambling losses, only up to gambling winnings')],
    ['17', fact('/scheduleALine18')],
  ]
}

const schSE = who => [
  ['2', fact(`/scheduleSE${who}Line2`)],
  ['3', fact(`/scheduleSE${who}Line3`)],
  ['4a', fact(`/scheduleSE${who}Line4a`)],
  ['4c', fact(`/scheduleSE${who}Line4c`)],
  ['6', fact(`/scheduleSE${who}Line6`)],
  ['8a', fact(`/scheduleSE${who}Line8a`)],
  ['8d', fact(`/scheduleSE${who}Line8a`, 'line 8a (lines 8b and 8c are 0 here)')],
  ['9', fact(`/scheduleSE${who}Line9`)],
  ['10', fact(`/scheduleSE${who}Line10`)],
  ['11', fact(`/scheduleSE${who}Line11`)],
  ['12', fact(`/scheduleSE${who}Line12`)],
  ['13', fact(`/scheduleSE${who}Line13`)],
]

const f8606 = who => {
  const b = `/form8606${who}Line`
  return [
    ...['1', '2', '3', '4', '5', '6', '7', '8', '9', '11', '12', '13', '14'].map(l => [l, fact(b + l)]),
    ['15a', calc(F => F(b + '7') === null || F(b + '12') === null ? null : F(b + '7') - F(b + '12'), 'line 7 minus line 12')],
    ['15c', fact(b + '15c')],
    ['16', calc(F => F(b + '8'), 'line 8 (Part I was completed)')],
    ['17', calc(F => F(b + '11'), 'line 11 (Part I was completed)')],
    ['18', fact(b + '18')],
    // Part III (Roth IRA payouts): line 20 (first-time homebuyer) and 25b (disaster) stop the checker, so they are 0
    ['19', fact(b + '19')],
    ['21', fact(b + '21', 'line 19 (line 20 is 0: first-time homebuyer payouts stop the checker)')],
    ['22', fact(b + '22')],
    ['23', fact(b + '23')],
    ['24', calc(F => (F(b + '23') > 0 ? F(b + '24') : 0), 'Roth conversion basis (skipped when line 23 is 0)')],
    ['25a', calc(F => (F(b + '23') > 0 ? F(b + '25a') : 0), 'line 23 minus line 24 (skipped when line 23 is 0)')],
    ['25c', calc(F => (F(b + '23') > 0 ? F(b + '25c') : 0), 'line 25a (line 25b is 0: disaster payouts stop the checker)')],
  ]
}

const f8959 = F => [
  ['1', fact('/form8959Line1')],
  ['4', fact('/form8959Line1', 'line 1 (lines 2 and 3 are 0 here)')],
  ['5', fact('/form8959Line5')],
  ['6', fact('/form8959Line6')],
  ['7', fact('/form8959Line7')],
  ['8', fact('/form8959Line13')],
  ...(nz(F('/form8959Line13')) ? [   // Part II only matters with self-employment income
    ['9', fact('/form8959Line5', 'the same threshold as line 5')],
    ['10', fact('/form8959Line1', 'line 4')],
    ['11', fact('/form8959Line16')],
    ['12', fact('/form8959Line17')],
    ['13', fact('/form8959Line18')]] : []),
  ['18', fact('/schedule2Line11', 'lines 7, 13 and 17')],
  ['19', fact('/form8959Line19')],
  ['20', fact('/form8959Line1', 'line 1')],
  ['21', fact('/form8959Line21')],
  ['22', fact('/form8959Line24')],
  ['24', fact('/form8959Line24')],
]

// Schedule D four-column rows
const SD_ROWS = ['1a', '1b', '2', '3', '8a', '8b', '9', '10']
const schD = () => [
  ['4', fact('/scheduleDLine4', 'Form 6781 line 8')],
  ['6', fact('/scheduleDLine6')],
  ['7', fact('/scheduleDLine7')],
  ['11', fact('/scheduleDLine11', 'Form 6781 line 9')],
  ['13', fact('/scheduleDLine13')],
  ['14', fact('/scheduleDLine14')],
  ['15', fact('/scheduleDLine15')],
  ['16', fact('/scheduleDLine16')],
  ['21', fact('/scheduleDLine21')],
  ['18', blank('28% rate gain worksheet is not filled here')],
  ['19', blank('Unrecaptured section 1250 gain worksheet is not filled here')],
]

// Form 8995 (2025 numbering: the graph's lines 18 and 19 are 2025's 16 and 17). Lines 3, 7, 16 and 17 are printed
// in parentheses on the form, so the amount goes in without a sign.
const f8995 = () => [
  ...['2', '4', '5', '6', '8', '9', '10', '11', '12', '13', '14', '15'].map(l => [l, fact(`/form8995Line${l}`)]),
  ['3', calc(F => F('/form8995Line3') === null ? null : -F('/form8995Line3'), 'last year\'s QBI loss carryforward (you answered qbiLossCarryforward)')],
  ['7', calc(F => F('/form8995Line7') === null ? null : -F('/form8995Line7'), 'last year\'s REIT/PTP loss carryforward (you answered qbiReitLossCarryforward)')],
  ['16', calc(F => F('/form8995Line18') === null ? null : -F('/form8995Line18'), 'lines 2 + 3 if negative: carry to 2026 line 3')],
  ['17', calc(F => F('/form8995Line19') === null ? null : -F('/form8995Line19'), 'lines 6 + 7 if negative: carry to 2026 line 7')],
]
async function f8995Rows(pdf, form, { out, filled, blanks }) {
  const rows = out.form8995?.line1 || []
  const m = MAP['f8995-2025'].rows; const f = pdf.getForm()
  rows.slice(0, 5).forEach((r, i) => {
    if (!r.qbi) return
    f.getTextField(m[i]).setText(fmt(r.qbi))
    filled.push({ where: `Form 8995 line 1${['i', 'ii', 'iii', 'iv', 'v'][i]} column (c)`, value: dollars(r.qbi), from: r.from })
  })
  if (rows.length) blanks.push({ where: 'Form 8995 line 1 columns (a) and (b)', reason: 'Each business\'s name and taxpayer ID number: you fill them, in the same order as Schedule C' })
  if (rows.length > 5) blanks.push({ where: 'Form 8995 line 1 statement', reason: 'More than five businesses: attach a statement with the rest (line 2 already includes them)' })
  if (rows.filter(r => r.qbi).length > 1) blanks.push({ where: 'Form 8995 line 1 column (c)', reason: out.form8995.note })
}

// Form 8960 (individuals). Lines 3, 4a-4c, 5b, 5c, 6, 7, 9a, 9c and 10 are 0 or stops here; 9b is 0 (see the flag).
const f8960 = () => [...['1', '2', '5a', '5d', '8', '11', '12', '13', '14', '15', '16', '17'].map(l => [l, fact(`/form8960Line${l}`)]),
  ['9b', blank('State and local income tax allocable to investment income: 0 here. You may allocate part of it (for example by line 8 / AGI); it can only lower the tax')]]
// Form 6251. Lines 2b-2f, 2h, 2j-3 are stops; Part III only when line 7 says so; lines 35-37 are skipped because line 14 is 0.
const f6251 = F => [...['1a', '1b', '2a', '2g', '2i', '4', '5', '6', '7', '8', '9', '10', '11'].map(l => [l, fact(`/form6251Line${l}`)]),
  ...(F('/form6251PartIIIApplies') && nz(F('/form6251Line6')) ? ['12', '13', '14', '15', '16', '17', '18', '19', '20', '21', '22', '23', '24', '25', '26', '27', '28', '29',
    '30', '31', '32', '33', '34', '38', '39', '40'].map(l => [l, fact(`/form6251Line${l}`)]) : [])]

// Form 8863. Page 1 (Parts I and II) plus page 2 lines 27-31 for the first student; each further student gets a copy with only page 2 filled.
// Line 20 (student name and SSN), 21 and 22 (school names, addresses, EINs) are never filled; lines 23-26 are checkboxes the filer ticks.
const f8863 = (F, st) => st.first ? [
  ...['1', '2', '3', '4', '5', '7', '8', '9', '10', '11', '12', '13', '14', '15', '16', '18', '19'].map(l => [l, fact(`/form8863Line${{ 13: '2', 14: '3', 16: '5' }[l] ?? l}`)]),
  ...f8863Student(st)] : f8863Student(st)
const f8863Student = st => ['27', '28', '29', '30', '31'].map(l => [l, calc(F => F(`/students/#${st.id}/line${l}`), `student ${st.i + 1}${st.name ? ` (${st.name})` : ''}: ${E.FACT_META[`/students/*/line${l}`].description.replace(/^(\[[^\]]+\]\s*)+/, '')}`)])
const f8863Extra = st => async (pdf, form, { F, filled, blanks }) => {
  const m = MAP['f8863-2025']; const f = pdf.getForm()
  const b = `/students/#${st.id}`; const yn = v => v === true ? 'Yes' : v === false ? 'No' : '?'
  blanks.push({ where: `${form.name} lines 20-26`, reason: `Student name and SSN, school names, addresses and EINs (from Form 1098-T) are yours to fill. Tick lines 23-26 from your answers: 23 ${yn(F(`${b}/aotcClaimed4Years`))}, 24 ${yn(F(`${b}/halfTimeDegree`))}, 25 ${yn(F(`${b}/firstFourYearsDone`))}, 26 ${yn(F(`${b}/felonyDrug`))}` })
  if (!st.first) return
  for (const [l, t] of [['6', F('/form8863Line6Times1000')], ['17', F('/form8863Line17Times1000')]]) {
    const live = l === '6' ? nz(F('/form8863Line1')) && F('/form8863Line4') > 0 : nz(F('/form8863Line10')) && F('/form8863Line15') > 0
    if (!live || t === null) continue
    const [whole, dec] = (Math.round(t) / 1000).toFixed(3).split('.')
    f.getTextField(m[`line${l}`][0]).setText(whole); f.getTextField(m[`line${l}`][1]).setText(dec)
    filled.push({ where: `${form.name} line ${l}`, value: Number((Math.round(t) / 1000).toFixed(3)), from: describe(`/form8863Line${l}Times1000`) })
  }
  if (F('/aotcRefundNotAllowed') === true && nz(F('/form8863Line7'))) {
    f.getCheckBox(m.line7box).check(); filled.push({ where: `${form.name} line 7 box`, value: 'checked', from: 'you said the under-24 tests apply (no refundable credit)' })
  }
}

const nz = v => v !== null && v !== undefined && v !== 0 && v !== false

/**
 * Fill the forms. Returns { forms: [{file, name, bytes}], explain (Markdown), filled, blanks }.
 * Refuses (throws) while the checker still has questions.
 */
export async function fillForms(input, { taxYear = 2025, answers = [] } = {}) {
  if (taxYear !== 2025) throw new Error('The form filler only has the 2025 forms so far (taxYear 2025)')
  const out = E.evaluate(input)
  if (out.questions.length) {
    const e = new Error(`The checker still has ${out.questions.length} question(s); answer them first, then fill. First: ${out.questions[0].question}`)
    e.questions = out.questions
    throw e
  }
  const blocking = out.flags.filter(f => f.blocking)
  if (blocking.length) throw new Error(`Nothing was filled: ${blocking.map(f => f.label).join('; ')}. Fix that with the filer first.`)
  const checks = checkInputs(input, taxYear)
  if (checks.impossible.length) throw new Error(`Some numbers can't be right as typed, so nothing was filled: ${checks.impossible.map(x => `${x.where}: ${x.problem}`).join('; ')}. Re-read those boxes on the form.`)
  const open = checks.unusual.filter(u => !u.confirmed)
  if (open.length) throw new Error(`The filer must confirm ${open.length} unusual number(s) against the paper form first (pass the ids in confirmedUnusual): ${open.map(u => `[${u.id}] ${u.note}`).join(' ')}`)
  const sources = trace(input, input.sources)
  const changed = changedAfterImport(sources)
  if (changed.length) throw new Error(`These items were read from an issuer's file and then changed: ${changed.map(c => `${c.where} (${c.file})`).join(', ')}. Nothing was filled. If the issuer sent a corrected form, import the corrected file; never edit imported numbers by hand.`)
  const F = out.fact
  const plan = []   // {doc, name, lines: [[line, how]], extra(form, rec)}
  plan.push({ doc: 'f1040-2025', name: 'Form 1040', lines: f1040(F, input) })
  if (['3', '8b', '8f', '8i', '8z', '13', '15', '18', '21', 'Form1099KEntry'].map(l => F('/schedule1' + (l.startsWith('F') ? '' : 'Line') + l)).some(nz) || F('/hasOtherIncomeOrAdjustments'))
    plan.push({ doc: 'f1040s1-2025', name: 'Schedule 1', lines: sch1(F), extra: sch1Entry })
  if (nz(F('/form1040Line13a'))) plan.push({ doc: 'f1040s1a-2025', name: 'Schedule 1-A', lines: sch1a() })
  if ([F('/schedule2Line2'), F('/schedule2Line4'), F('/schedule2Line5'), F('/schedule2Line6'), F('/schedule2Line11'), F('/schedule2Line13c')].some(nz)) plan.push({ doc: 'f1040s2-2025', name: 'Schedule 2', lines: sch2() })
  if ([F('/schedule3Line1'), F('/schedule3Line2'), F('/schedule3Line3'), F('/schedule3Line11')].some(nz)) plan.push({ doc: 'f1040s3-2025', name: 'Schedule 3', lines: sch3(F) })
  if ([F('/schedule8812Line8'), F('/schedule8812Line27')].some(nz)) plan.push({ doc: 'f1040s8812-2025', name: 'Schedule 8812', lines: s8812(F) })
  if (F('/careAny') || nz(F('/form2441Line12')) || nz(F('/form2441Line11'))) plan.push({ doc: 'f2441-2025', name: 'Form 2441', lines: f2441(F), extra: f2441Line8 })
  if (F('/itemizes')) plan.push({ doc: 'f1040sa-2025', name: 'Schedule A', lines: schA(F, input) })
  if (F('/scheduleBRequired')) plan.push({ doc: 'f1040sb-2025', name: 'Schedule B', lines: [
    ['2', fact('/scheduleBLine1Total', 'the payers listed on line 1')],
    ['3', blank('Excludable savings bond interest (Form 8815) is not covered')],
    ['4', fact('/form1040Line2b')],
    ['6', fact('/form1040Line3b')],
  ], extra: schBPayers })
  if (F('/scheduleDRequired')) plan.push({ doc: 'f1040sd-2025', name: 'Schedule D', lines: schD(), extra: schDColumns })
  for (const who of ['You', 'Spouse']) {
    if (nz(F(`/scheduleSE${who}Line12`))) plan.push({ doc: 'f1040sse-2025', name: `Schedule SE (${who === 'You' ? 'you' : 'spouse'})`, lines: schSE(who), suffix: who.toLowerCase() })
    if ([F(`/form8606${who}Line1`), F(`/form8606${who}Line7`), F(`/form8606${who}Line8`), F(`/form8606${who}Line19`)].some(nz))
      plan.push({ doc: 'f8606-2025', name: `Form 8606 (${who === 'You' ? 'you' : 'spouse'})`, lines: f8606(who), suffix: who.toLowerCase(), extra: f8606Line10(who) })
  }
  for (const h of out.form8889 || []) {
    const who = h.whose === 'spouse' ? 'spouse' : 'you'
    plan.push({ doc: 'f8889-2025', name: `Form 8889 (${who})`, lines: f8889(h), suffix: who + ((out.form8889.filter(x => x.whose === h.whose).length > 1) ? h.hsa : ''), extra: f8889Boxes(h) })
  }
  if (F('/form8863Needed')) (input.students || []).forEach((_, i) => {
    const st = { i, id: E.stableId('students', i), name: input.students[i].name, first: i === 0 }
    if (!st.first && !nz(F(`/students/#${st.id}/line30`)) && !nz(F(`/students/#${st.id}/line31`))) return
    plan.push({ doc: 'f8863-2025', name: st.first ? 'Form 8863' : `Form 8863 page 2 (student ${i + 1})`, lines: f8863(F, st), suffix: st.first ? '' : `student${i + 1}`, extra: f8863Extra(st) })
  })
  if (F('/form8960Needed')) plan.push({ doc: 'f8960-2025', name: 'Form 8960', lines: f8960() })
  if (F('/form6251Needed')) plan.push({ doc: 'f6251-2025', name: 'Form 6251', lines: f6251(F) })
  if (F('/form8995Needed')) plan.push({ doc: 'f8995-2025', name: 'Form 8995', lines: f8995(), extra: f8995Rows })
  if ([F('/form8959Line7'), F('/form8959Line18'), F('/form8959Line24')].some(nz)) plan.push({ doc: 'f8959-2025', name: 'Form 8959', lines: f8959(F) })

  const forms = []; const filled = []; const blanks = []
  const ctx = { F, out, input, filled, blanks }
  for (const [who, W] of [['you', 'You'], ['spouse', 'Spouse']]) if (nz(F(`/form5329${W}Line1`)))
    blanks.push({ where: `Form 5329 Part I (${who})`, reason: `Not filled by this tool: an early Roth payout needs Form 5329. Its line 1 is ${F(`/form5329${W}Line1`)} and line 4 (the 10%) is ${F(`/form5329${W}Line4`)}; that tax is already on Schedule 2 line 8.` })
  for (const form of plan) {
    const pdf = await loadBlank(form.doc)
    const fieldsMap = MAP[form.doc].lines
    const set = (name, text) => pdf.getForm().getTextField(name).setText(text)
    for (const [line, how] of form.lines) {
      const where = `${form.name} line ${line}`
      if (how.blank) { blanks.push({ where, reason: how.blank }); continue }
      const v = how.p ? F(how.p) : how.calc(F)
      if (v === null || v === undefined) { blanks.push({ where, reason: reasonFor(out, how.p) }); continue }
      if (typeof v !== 'number' || v === 0) continue   // zero and yes/no lines are left for the filer's own neatness
      if (!fieldsMap[line]) throw new Error(`no field mapped for ${where}`)
      const paren = form.doc === 'f1040sd-2025' && ['6', '14'].includes(line)   // printed in parentheses on the form
      set(fieldsMap[line], fmt(paren ? Math.abs(v) : v, paren))
      filled.push({ where, value: dollars(v), from: how.from || describe(how.p), fact: how.p || null })
    }
    if (form.extra) await form.extra(pdf, form, ctx)
    const file = `${form.doc.replace('-2025', '')}${form.suffix ? '_' + form.suffix : ''}_2025.pdf`
    forms.push({ file, name: form.name, bytes: await pdf.save() })
  }
  // Form 8949: one copy per box, eleven rows per copy
  const rows8949 = (out.sales || []).filter(r => r.form8949_box)
  const byBox = Object.groupBy(rows8949, r => r.form8949_box)
  for (const [box, rows] of Object.entries(byBox)) {
    for (let start = 0, n = 1; start < rows.length; start += 11, n++) {
      const pdf = await loadBlank('f8949-2025')
      fill8949(pdf, box, rows.slice(start, start + 11), ctx)
      forms.push({ file: `f8949_box${box}${rows.length > 11 ? '_' + n : ''}_2025.pdf`, name: `Form 8949 box ${box}`, bytes: await pdf.save() })
    }
  }
  if (rows8949.length) blanks.push({ where: 'Form 8949 columns (b) and (c)', reason: 'Dates acquired and sold are not in the input: copy them from each 1099-B, or write VARIOUS for a summary row' })
  blanks.push({ where: 'Names, SSNs, address, filing status boxes, dependents, bank details, signature', reason: 'Not in these drafts. Add them on the private page (tax_add_identity), which writes finished copies to another folder, or by hand. Signatures are always yours.' })
  if (nz(F('/form1040Line27a')) && nz(F('/eicChildren'))) blanks.push({ where: 'Schedule EIC', reason: 'It holds only each child\'s name, SSN, birth year, relationship and months lived with you: you fill it (the credit itself is on line 27a)' })
  if (F('/careAny')) blanks.push({ where: 'Form 2441 lines 1 and 2', reason: 'Care providers and qualifying persons are names and ID numbers: you fill them (column (d) of line 2 should add up to the expenses the checker used)' })
  if ((input.businesses || []).length) blanks.push({ where: 'Schedule C', reason: 'Not filled yet: the checker figures lines 1-31 (see its scheduleC output), but this tool does not write Schedule C' })
  if (nz(F('/form6781Line7'))) blanks.push({ where: 'Form 6781', reason: `Not filled by this tool: line 7 is ${fmt(F('/form6781Line7'))}, line 8 ${fmt(F('/form6781Line8'))}, line 9 ${fmt(F('/form6781Line9'))} (already on Schedule D lines 4 and 11)` })
  if (!F('/form8995Computed') && nz(F('/form1040Line13b'))) blanks.push({ where: 'Form 8995 or 8995-A (QBI deduction)', reason: 'The deduction on line 13a is the amount you entered (Form 8995-A or K-1 amounts); this tool does not fill those forms' })
  return { forms, filled, blanks, stops: out.stops, flags: out.flags, checks, sources, explain: explain(out, filled, blanks, checks, sources, answers) }
}

async function loadBlank(doc) {
  const v = MANIFEST[doc].versions.at(-1)
  const pdf = await PDFDocument.load(fs.readFileSync(path.join(ROOT, 'irs_sources', v.file)))
  return pdf
}

function describe(p) {
  const m = E.FACT_META[p]
  return m ? m.description.replace(/^\[[^\]]+\]\s*/g, '') : p
}

function reasonFor(out, p) {
  if (out.stops.length) return `Not figured: ${out.stops.map(s => s.reason.replace(/^\[[^\]]+\]\s*/g, '')).join('; ')} (see the checker's stops)`
  return p ? `Not figured: ${describe(p)}` : 'Not figured'
}

async function schBPayers(pdf, form, { F, input, filled }) {
  const f = pdf.getForm()
  const put = (rows, items, what, amount) => {
    const list = items.map((it, i) => [it.payer || `${what} ${i + 1}`, amount(i)]).filter(([, v]) => nz(v))
    if (list.length > rows.length) throw new Error(`Schedule B has ${rows.length} ${what} rows; ${list.length} payers need a continuation sheet`)
    list.forEach(([name, v], i) => {
      f.getTextField(rows[i][0]).setText(String(name).slice(0, 60)); f.getTextField(rows[i][1]).setText(fmt(v))
      filled.push({ where: `Schedule B ${what} payer ${i + 1}`, value: dollars(v), from: `${what === 'interest' ? '1099-INT boxes 1 and 3' : '1099-DIV box 1a'} for this payer` })
    })
  }
  const intItems = input.interest || []; const divItems = input.dividends || []
  put(PRIOR['f1040sb-2025'].interestPayers, intItems, 'interest', i => F(`/interestReports/#${E.stableId('interest', i)}/taxableInterestGross`))
  put(PRIOR['f1040sb-2025'].dividendPayers, divItems, 'dividend', i => F(`/dividendReports/#${E.stableId('dividends', i)}/box1a`))
}

async function schDColumns(pdf, form, { F, filled }) {
  const f = pdf.getForm(); const cols = MAP['f1040sd-2025'].columns
  for (const row of SD_ROWS) for (const c of 'degh') {
    const v = F(`/scheduleDLine${row}${c}`)
    if (!nz(v)) continue
    f.getTextField(cols[row][c]).setText(fmt(v))
    filled.push({ where: `Schedule D line ${row} column (${c})`, value: dollars(v), from: describe(`/scheduleDLine${row}${c}`), fact: `/scheduleDLine${row}${c}` })
  }
}

async function f2441Line8(pdf, form, { F, filled, blanks }) {
  const r = F('/form2441Line8')
  if (r === null) { blanks.push({ where: 'Form 2441 line 8', reason: 'Not figured' }); return }
  pdf.getForm().getTextField(MAP['f2441-2025'].line8).setText(String(Math.round(r * 100)).padStart(2, '0'))
  filled.push({ where: 'Form 2441 line 8', value: r, from: describe('/form2441Line8') })
}

function f8606Line10(who) {
  return async (pdf, form, { F, filled, blanks }) => {
    const t = F(`/form8606${who}Line10Times1000`)
    if (t === null) { blanks.push({ where: `${form.name} line 10`, reason: 'Not figured' }); return }
    const r = t / 1000   // the ratio, kept to 5 places
    const [whole, dec] = r.toFixed(5).split('.')
    const [fw, fd] = MAP['f8606-2025'].line10
    pdf.getForm().getTextField(fw).setText(whole); pdf.getForm().getTextField(fd).setText(dec)
    filled.push({ where: `${form.name} line 10`, value: Number(r.toFixed(5)), from: describe(`/form8606${who}Line10Times1000`) })
  }
}

function fill8949(pdf, box, rows, { filled }) {
  const f = pdf.getForm(); const part = 'ABCGHI'.includes(box) ? 0 : 1
  const P = MAP['f8949-2025'].parts[part]
  f.getCheckBox(P.boxes[box]).check()
  const tot = { d: 0, e: 0, g: 0, h: 0 }
  rows.forEach((r, i) => {
    const cells = P.rows[i]
    if (r.description) f.getTextField(cells.a).setText(String(r.description).slice(0, 40))
    if (r.g_codes) f.getTextField(cells.f).setText(r.g_codes)
    for (const [c, k] of [['d', 'd_proceeds'], ['e', 'e_basis'], ['g', 'g_adjustment'], ['h', 'h_gain_or_loss']]) {
      if (!nz(r[k])) continue
      f.getTextField(cells[c]).setText(fmt(r[k])); tot[c] += dollars(r[k])
    }
    filled.push({ where: `Form 8949 box ${box} row ${i + 1}`, value: dollars(r.h_gain_or_loss), from: `sale ${r.sale + 1}: proceeds ${fmt(r.d_proceeds)}, basis ${fmt(r.e_basis)}${r.g_adjustment ? `, adjustment ${fmt(r.g_adjustment)} (${r.g_codes})` : ''}` })
  })
  for (const c of 'degh') if (tot[c]) f.getTextField(P.totals[c]).setText(fmt(tot[c]))
}

function explain(out, filled, blanks, checks, sources, answers = []) {
  const L = []
  L.push('# How each line was figured (2025)', '')
  L.push('Every amount below came from the checker, which follows the IRS rules cited at the end. Amounts are rounded to whole dollars.')
  L.push('A blank line means the checker could not figure it; the reason is in the second table. Review everything, add what is missing, then sign.', '')
  if (out.stops.length) {
    L.push('## Stops (the checker could not finish these parts)', '')
    for (const s of out.stops) L.push(`- ${s.reason.replace(/^(\[[^\]]+\]\s*)+/, '')}`)
    L.push('')
  }
  L.push('## Filled lines', '', '| Line | Amount | Where it came from |', '|---|---:|---|')
  for (const r of filled) L.push(`| ${r.where} | ${typeof r.value === 'number' && !Number.isInteger(r.value) ? r.value : fmt(r.value)} | ${r.from} |`)
  L.push('', '## Left blank for you', '', '| Line | Why |', '|---|---|')
  for (const b of blanks) L.push(`| ${b.where} | ${b.reason} |`)
  if (out.flags?.length) { L.push('', '## Checks to make', ''); for (const fl of out.flags) L.push(`- ${fl.label}`) }
  if (answers.length) {
    L.push('', '## Your answers (read each one: every one changes your tax)', '', '| Question | Answer used |', '|---|---|')
    for (const a of answers) L.push(`| ${String(a.text).replace(/\|/g, '/').replace(/\n/g, ' ')} | ${a.show} |`)
  }
  L.push('', '## Where the numbers came from', '', '| Item | Source | Status |', '|---|---|---|')
  for (const t of sources) L.push(`| ${t.where} | ${t.source}${t.file ? ` (${t.file})` : ''} | ${t.status} |`)
  if (checks.unusual.length) { L.push('', '## Unusual numbers the filer confirmed', ''); for (const u of checks.unusual) L.push(`- ${u.where}: ${u.note}`) }
  L.push('', 'filing_receipt.json beside these forms holds the inputs and a fingerprint of each file. To see whether anything changed since, ask the assistant to run tax_verify_filled_forms on this folder.')
  L.push('', '## Rules used', '')
  for (const c of out.citations || []) L.push(`- **${c.rule}**: ${c.statement} (${c.sources.map(s => `${s.doc}${s.page ? ' p.' + s.page : ''}`).join('; ')})`)
  return L.join('\n') + '\n'
}

export const RECEIPT = 'filing_receipt.json'
const EXPLAIN = 'how_each_line_was_figured.md'

/** Write the forms, the explain page and the receipt. Returns the file list. */
export function writeFilled(outDir, r, input, { taxYear = 2025, allowSyncedFolder = false } = {}) {
  prepareOutDir(outDir, { allowSyncedFolder })   // owner-only folder; refuses iCloud, Dropbox, OneDrive and the like
  const files = [...r.forms.map(f => [f.file, f.bytes]), [EXPLAIN, Buffer.from(r.explain)]]
  for (const [name, bytes] of files) writePrivate(path.join(outDir, name), bytes)
  const receipt = {
    what: 'Receipt for draft tax forms filled by tax-guard. Not tax advice; the filer reviews, completes and signs. This file lets anyone see later whether the forms or inputs changed (tax_verify_filled_forms). Whoever controls this computer can also edit this file, so it is a record for the filer, not proof for anyone else.',
    made_by: { ...TOOL, engine_commit: E.DICTIONARY_INFO.engineCommit }, made_at: new Date().toISOString(), tax_year: taxYear,
    inputs: input, inputs_sha256: sha256(canonical(input)),
    where_numbers_came_from: r.sources, unusual_confirmed_by_filer: r.checks.unusual,
    filled: r.filled.map(f => ({ where: f.where, value: f.value })),
    files: files.map(([name, bytes]) => ({ file: name, sha256: sha256(bytes) })),
  }
  writePrivate(path.join(outDir, RECEIPT), JSON.stringify(receipt, null, 1))
  return [...files.map(([n]) => n), RECEIPT]
}

/** Compare a folder with its receipt: changed or missing files, and whether the receipt's inputs still give the same lines. */
export async function verifyFilled(dir) {
  const rp = path.join(dir, RECEIPT)
  if (!fs.existsSync(rp)) throw new Error(`No ${RECEIPT} in ${dir}: these forms were not filled by this tool, or the receipt was removed`)
  const rec = JSON.parse(fs.readFileSync(rp, 'utf8'))
  const files = rec.files.map(f => {
    const p = path.join(dir, f.file)
    if (!fs.existsSync(p)) return { file: f.file, status: 'missing' }
    return { file: f.file, status: sha256(fs.readFileSync(p)) === f.sha256 ? 'unchanged' : 'CHANGED since filling' }
  })
  const extra = fs.readdirSync(dir).filter(n => n.endsWith('.pdf') && !rec.files.some(f => f.file === n))
  const inputsIntact = sha256(canonical(rec.inputs)) === rec.inputs_sha256
  let recompute
  try {
    const again = await fillForms(rec.inputs, { taxYear: rec.tax_year })
    const now = new Map(again.filled.map(f => [f.where, f.value]))
    const diffs = rec.filled.filter(f => now.get(f.where) !== f.value).map(f => ({ where: f.where, receipt: f.value, figured_now: now.get(f.where) ?? null }))
    for (const f of again.filled) if (!rec.filled.some(x => x.where === f.where)) diffs.push({ where: f.where, receipt: null, figured_now: f.value })
    recompute = { same_lines: diffs.length === 0, differences: diffs }
  } catch (e) { recompute = { same_lines: false, error: e.message } }
  const changed = files.filter(f => f.status !== 'unchanged')
  const ok = !changed.length && inputsIntact && recompute.same_lines
  return {
    verdict: ok ? 'Matches the receipt: no file changed since filling, and the inputs still give the same lines.'
      : 'Does NOT match the receipt: see files, inputs_intact and recompute.',
    files, pdfs_not_in_receipt: extra, inputs_intact: inputsIntact, recompute,
    filled_at: rec.made_at, made_by: rec.made_by, where_numbers_came_from: rec.where_numbers_came_from,
    limits: 'A match means nothing changed since filling. It does not mean the inputs were true: someone could have typed wrong numbers before filling, or rewritten the receipt. Different engine versions can also differ.',
  }
}

// CLI: node mcp/fill_forms.mjs input.json outdir
if (process.argv[1] && path.basename(process.argv[1]) === 'fill_forms.mjs' && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const [inFile, outDir] = process.argv.slice(2)
  if (!inFile || !outDir) { console.error('usage: node mcp/fill_forms.mjs input.json outdir'); process.exit(2) }
  const input = JSON.parse(fs.readFileSync(inFile, 'utf8'))
  const r = await fillForms(input)
  writeFilled(outDir, r, input)
  console.log(`${r.forms.length} forms, ${r.filled.length} lines filled, ${r.blanks.length} left blank -> ${outDir}`)
}
