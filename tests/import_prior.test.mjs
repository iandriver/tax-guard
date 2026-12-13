// Start-from-last-year tests: fill the pinned blank 2025 IRS forms with sample numbers, read them back,
// and check the carryovers, the expected-forms list, privacy, and what happens with files it can't read.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { PDFDocument } from 'pdf-lib'
const warn = console.warn; console.warn = (...x) => { if (!/XFA/.test(String(x[0]))) warn(...x) }   // pdf-lib notes every IRS form drops its XFA copy
import { importPriorReturn, money } from '../mcp/import_prior.mjs'
import { evaluate } from '../mcp/engine.mjs'

const ROOT = new URL('..', import.meta.url).pathname
const MAP = JSON.parse(fs.readFileSync(ROOT + 'mcp/prior2025_fields.json'))
const SRC = ROOT + 'irs_sources/'
const blank = k => SRC + fs.readdirSync(SRC).find(f => f.startsWith(k + '__') && f.endsWith('.pdf'))
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'prior-'))
let fails = 0
const check = (ok, msg) => { if (!ok) { fails++; console.log('FAIL  ' + msg) } else console.log('ok    ' + msg) }
const SECRET = 'ZZSECRET-123-45-6789'   // put in every field the importer must not read

/** Fill a blank 2025 form: mapped lines by label, extra fields by name, everything else with SECRET. */
async function fill(k, lines, extra = {}, out = k, { flatten = false, title } = {}) {
  const doc = await PDFDocument.load(fs.readFileSync(blank(k)))
  const form = doc.getForm(), m = MAP[k]
  const want = { ...extra }
  for (const [l, v] of Object.entries(lines)) want[m.lines[l]] = String(v)
  const skip = new Set([...Object.values(m.lines), ...(m.interestPayers || []).flat(), ...(m.dividendPayers || []).flat(), m.businessName, m.activity].filter(Boolean))
  for (const f of form.getFields()) {
    if (f.constructor.name !== 'PDFTextField') continue
    const n = f.getName()
    try { if (n in want) f.setText(want[n]); else if (!skip.has(n)) { const max = f.getMaxLength(); f.setText(max ? SECRET.slice(0, max) : SECRET) } } catch { }
  }
  if (title) doc.setTitle(title)
  if (flatten) form.flatten()
  const p = path.join(tmp, out + '.pdf')
  fs.writeFileSync(p, await doc.save())
  return p
}

// money(): the ways people and software write amounts
check(money('12,345.') === 12345 && money('(1,500)') === -1500 && money('-200.50') === -200.5 && money('') === undefined && Number.isNaN(money('abc')), 'money() reads 12,345. / (1,500) / -200.50, blank as missing, text as unreadable')

// A 2025 return with a capital loss carryover, IRA basis, a small business and investment income
const sb = MAP['f1040sb-2025']
const files = [
  await fill('f1040-2025', { '1a': '85,000.', '2b': 1200, '3b': 900, '7a': '(3,000)', '9': 83100, '11a': 80000, '12e': 15750, '15': '40,000', '16': 4500, '24': 9000, '25a': 7000, '34': 0, '36': 500, '37': 2000 }),
  await fill('f1040sd-2025', { '7': '(5,000)', '15': '(2,000)', '16': '(7,000)', '21': '(3,000)' }),
  await fill('f8606-2025', { '14': '7,000' }),
  await fill('f1040sb-2025', { '2': 1200, '4': 1200, '6': 900 }, { [sb.interestPayers[0][0]]: 'First Bank', [sb.interestPayers[0][1]]: '1,200', [sb.dividendPayers[0][0]]: 'Index Fund Co', [sb.dividendPayers[0][1]]: '900' }),
  await fill('f1040sc-2025', { '1': 30000, '28': 8000, '29': 22000, '31': 22000 }, { [MAP['f1040sc-2025'].businessName]: 'Ian Design Studio' }),
  await fill('f1040s2-2025', { '4': 3108 }),
]
const r = await importPriorReturn(files)
const a = r.carryovers.answers
check(r.read_from_2025.length === 6 && r.not_read.length === 0, `all 6 filled 2025 forms recognized (${r.read_from_2025.map(x => x.form).join(', ')})`)
check(a.hasCapitalLossCarryover === true && a.prior2025Line15 === 40000 && a.prior2025SchedDLine21 === -3000 && a.prior2025SchedDLine7 === -5000 && a.prior2025SchedDLine15 === -2000, 'capital loss carryover answers read from Schedule D 7/15/21 and 1040 line 15')
check(r.carryovers.form8606?.[0]?.line14_basis === 7000 && a.iraBasisOrConversion === true, 'Form 8606 line 14 basis 7,000 suggested for 2026 line 2')
check(r.needs_attention.some(x => /whose 2025 Form 8606/.test(x.note)), 'asks whose Form 8606 it is')
check(r.needs_attention.some(x => /line 36 applied 500/.test(x.note)), 'line 36 refund applied to 2026 is flagged as a 2026 payment')
const forms = r.expected_2026_forms.map(x => x.form)
check(forms.includes('W-2') && forms.filter(f => f === '1099-INT').length === 1 && forms.includes('1099-DIV') && forms.includes('1099-B or 1099-DA') && forms.some(f => /1099-NEC/.test(f)), `expected forms: ${forms.join(', ')}`)
check(r.expected_2026_forms.some(x => /First Bank/.test(x.why)) && r.expected_2026_forms.some(x => /Index Fund Co/.test(x.why)), 'Schedule B payers named, so each 1099 can be ticked off')
check(r.baseline_2025.agi_line11a === 80000 && r.baseline_2025.total_tax_line24 === 9000 && r.baseline_2025.self_employment_tax === 3108 && /swap/.test(r.baseline_2025.note), 'baseline: AGI, total tax, SE tax, and the 13a/13b swap note')
check(r.check_2025?.taxYear === 2025 && r.check_2025.proposed.form1040Line12e === 15750 && r.check_2025.proposed.form1040Line1a === 85000, 'check_2025 hands the filed lines to the 2025 checker')

// Amendment finder: a filed 2025 return that used the 2026 standard deduction; the 2025 checker should catch it
{
  const filed = await fill('f1040-2025', { '1a': 50000, '1z': 50000, '9': 50000, '11a': 50000, '12e': 16100, '14': 16100, '15': 33900, '16': 3846, '25a': 4000 }, {}, 'f1040-2025-mistake')
  const { proposed } = (await importPriorReturn([filed])).check_2025
  const E25 = await import('../mcp/engine.mjs?year=2025')
  const out = E25.evaluate({ filingStatus: 'single', w2s: [{ employer: 'E', box1: 50000, box2: 4000, box5: 50000 }],
    answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOtherIncomeOrAdjustments: false, youBornBefore1961: false },
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, qbiDeduction: 0 } })
  const verdict = k => { const l = out.lines.find(x => x.fact === '/' + k); return l.value === proposed[k] ? 'agree' : `disagree (${l.value})` }
  const v = Object.fromEntries(['form1040Line1a', 'form1040Line11a', 'form1040Line12e', 'form1040Line15', 'form1040Line16'].map(k => [k, verdict(k)]))
  check(v.form1040Line1a === 'agree' && v.form1040Line11a === 'agree' && v.form1040Line12e === 'disagree (15750)' && v.form1040Line15 === 'disagree (34250)' && /^disagree/.test(v.form1040Line16),
    `2025 checker flags a filed return that used the 2026 standard deduction: ${JSON.stringify(v)}`)
}
check(r.carryovers.businesses?.[0]?.name === 'Ian Design Studio', 'Schedule C business name carried to the 2026 business list')
check(!JSON.stringify(r).includes(SECRET.slice(0, 8)), 'nothing from unmapped fields (names, SSNs, addresses, bank numbers) appears in the output')

// The engine takes the carryover answers and figures 2026 Schedule D lines 6 and 14 (worksheet: 2,000 short, 2,000 long)
const out = evaluate({ filingStatus: 'single', sales: [{ form: '1099b', term: 'long', proceeds: 9000, basis: 5000, basisReportedToIrs: true }],
  answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasUnreportedWashSale: false, anyEmployerStockSales: false, youBornBefore1962: false, ...a } })
const sdLine = l => (out.scheduleD || []).find(x => x.line === l)?.h
const s6 = sdLine('6'), s14 = sdLine('14')
check(s6 === 2000 && s14 === 2000, `engine figures 2026 Schedule D line 6 = ${s6}, line 14 = ${s14} from the imported answers (expected 2,000 and 2,000)`)

// Files it cannot read are reported, not guessed at
const flat = await fill('f1040-2025', { '15': 40000 }, {}, 'flat', { flatten: true })
const old = await fill('f1040-2025', { '15': 40000 }, {}, 'old', { title: '2024 Form 1040' })
fs.writeFileSync(path.join(tmp, 'junk.pdf'), 'not a pdf')
const r2 = await importPriorReturn([flat, old, path.join(tmp, 'junk.pdf')])
check(r2.read_from_2025.length === 0 && r2.not_read.length === 3, 'flattened, wrong-year and broken PDFs: none read')
check(/flattened or scanned/.test(r2.not_read[0].note) && /2024/.test(r2.not_read[1].note) && /Not a readable PDF/.test(r2.not_read[2].note), 'each one gets a reason')

// A 1040 that shows a loss without Schedule D: asks for Schedule D instead of guessing
const r3 = await importPriorReturn([await fill('f1040-2025', { '7a': '(3,000)', '15': 1000 }, {}, 'only1040')])
check(r3.carryovers.answers.hasCapitalLossCarryover === undefined && r3.needs_attention.some(x => /add the 2025 Schedule D/.test(x.note)), 'loss on line 7a without Schedule D: asks for Schedule D')
// No loss: the carryover question is answered no
const r4 = await importPriorReturn([await fill('f1040-2025', { '1a': 50000, '15': 34250 }, {}, 'w2only')])
check(r4.carryovers.answers.hasCapitalLossCarryover === false && r4.expected_2026_forms.length === 1, 'wages only: no carryover, expect one W-2')
// A typo in a mapped line is reported, not read as zero
const r5 = await importPriorReturn([await fill('f1040-2025', { '15': '40,0OO' }, {}, 'typo')])
check(r5.read_from_2025[0].unreadable_lines?.includes('15'), 'an unreadable amount (letter O for zero) is listed, not read as 0')

fs.rmSync(tmp, { recursive: true, force: true })
console.log(fails ? `${fails} FAILED` : 'all prior-year import checks pass')
process.exit(fails ? 1 : 0)
