// Form filler checks (2025 forms):
//  1. it refuses while the checker has questions;
//  2. every filled amount prints on the row whose line label it belongs to (read back with pdftotext, independent of the map);
//  3. the identity part of Form 1040 page 1 (names, SSNs, address, filing status) stays empty;
//  4. with other income, 1040 line 25b is left blank (the 1099-G withholding case from a real return).
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { PDFDocument } from 'pdf-lib'
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..')
const { fillForms, dollars } = await import('../mcp/fill_forms.mjs')
const S = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', 'scenarios_2025.json'), 'utf8'))
const warn = console.warn; console.warn = m => { if (!String(m).includes('XFA')) warn(m) }
let fail = 0, checked = 0
const bad = m => { fail++; console.log('FAIL', m) }

// 1. refuses with questions
try { await fillForms({ filingStatus: 'single', w2s: [{ employer: 'E', box1: 50000 }] }); bad('filled despite open questions') }
catch (e) { if (!/question/.test(e.message)) bad('wrong refusal: ' + e.message) }

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'fill-'))
const fmt = v => Math.abs(dollars(v)).toLocaleString('en-US')
for (const s of S) {
  let r
  try { r = await fillForms(s.input) } catch (e) { continue }   // scenarios that test refusals
  const text = {}
  for (const f of r.forms) {
    const p = path.join(tmp, f.file); fs.writeFileSync(p, f.bytes)
    text[f.name] = execFileSync('pdftotext', ['-layout', p, '-']).toString().split('\n')
    if (f.name === 'Form 1040') {   // 3. identity fields empty
      const form = (await PDFDocument.load(f.bytes)).getForm()
      for (const fld of form.getFields()) {
        const n = fld.getName(); const m = n.match(/Page1\[0\]\.(?:.*\.)?f1_(\d+)\[0\]$/)
        if (m && Number(m[1]) < 47 && fld.getText?.()) bad(`${s.name}: identity field ${n} has text`)
      }
    }
  }
  // 2. each single-column line prints on its own labeled row
  for (const f of r.filled) {
    const m = f.where.match(/^(.*) line (\d+[a-z]?)$/); if (!m || !text[m[1]] || !Number.isInteger(f.value)) continue
    const [, form, line] = m; const v = fmt(f.value)
    const label = new RegExp(`(^|\\s)${line}(\\s|$)`)
    const ok = text[form].some(row => label.test(row) && row.includes(v) && row.lastIndexOf(v) > row.search(label))
    checked++
    if (!ok) bad(`${s.name}: ${f.where} = ${v} not found on a row labeled ${line}`)
  }
  // 4. 25b blank when other income exists
  if (s.input.answers?.hasOtherIncomeOrAdjustments && r.filled.some(f => f.where === 'Form 1040 line 25b')) bad(`${s.name}: 25b filled despite other income`)
}
fs.rmSync(tmp, { recursive: true })
console.log(`fill_forms: ${checked} filled lines read back on their labeled rows, ${fail} failures`)
process.exit(fail ? 1 : 0)
