// Importer tests: FDX Tax v6.6.0 samples (tests/fetch_tdx_samples.sh) plus a hand-built household.
import fs from 'node:fs'
import { importFiles } from '../mcp/import_fdx.mjs'
import { evaluate } from '../mcp/engine.mjs'
const dir = new URL('./fixtures/tdx/', import.meta.url).pathname
let fails = 0
const check = (ok, msg) => { if (!ok) { fails++; console.log('FAIL  ' + msg) } else console.log('ok    ' + msg) }

// 1. Every sample file is accounted for: imported, listed as not used, or flagged. Nothing dropped silently.
if (fs.existsSync(dir)) {
  const files = [...fs.readdirSync(dir + 'json').map(f => dir + 'json/' + f), ...fs.readdirSync(dir + 'itd').map(f => dir + 'itd/' + f)]
  let forms = 0, accounted = 0
  for (const f of files) {
    const r = await importFiles([f])
    const n = f.endsWith('.json') ? (JSON.parse(fs.readFileSync(f, 'utf8')).forms || []).length : null
    const got = new Set([...r.items, ...r.not_used].map(i => i.taxFormId)).size + r.needs_attention.filter(a => /not imported|no embedded/.test(a.note)).length
    if (n !== null) { forms += n; accounted += Math.min(got, n) }
    // the importer output must be accepted by the engine
    try { evaluate({ filingStatus: 'single', ...r.input }) } catch (e) { check(false, `engine rejected import of ${f.split('/').pop()}: ${e.message}`) }
  }
  check(accounted === forms, `${accounted} of ${forms} sample forms accounted for (imported, not used, or flagged)`)
  // 2. PDF and JSON give the same input for the same form type
  for (const t of ['Tax1099Int', 'Tax1099Div', 'Tax1099B', 'Tax1099Da', 'Tax1098']) {
    const a = await importFiles([`${dir}json/${t}.json`]), b = await importFiles([`${dir}itd/${t}.itd.pdf`])
    check(JSON.stringify(a.input) === JSON.stringify(b.input), `${t}: embedded PDF data matches the JSON sample`)
  }
  // 3. Field-by-field: every mapped sample value arrives unchanged
  const int = (await importFiles([`${dir}json/Tax1099Int.json`])).input.interest[0]
  check(int.box1 === 200 && int.box3 === 400 && int.box8 === 800 && int.box13 === 1300 && int.box5 === undefined, '1099-INT boxes map 1:1 (box 5 investment expenses deliberately not used)')
  const div = (await importFiles([`${dir}json/Tax1099Div.json`])).input.dividends[0]
  check(div.box1a === 200 && div.box1b === 300 && div.box2a === 500 && div.box2d === 800 && div.box13 === 1900, '1099-DIV boxes map 1:1')
  const m = (await importFiles([`${dir}json/Tax1098.json`])).input.mortgages[0]
  check(m.box1 === 200 && m.box2 === 300 && m.box4 === 400 && m.box5 === 500 && m.box6 === 600, '1098 boxes map 1:1')
  const vr = await importFiles([`${dir}json/Tax1098Vli.json`])
  const vl = vr.input.vehicleLoans[0]
  check(vl?.interest === 200 && !JSON.stringify(vr).includes('A123345678901234567'), '1098-VLI interest imported into vehicleLoans; the VIN is not echoed')
  check(vr.needs_attention.some(a => /Model year 2024/.test(a.note)) && vr.needs_attention.some(a => /Interest refund 500/.test(a.note)) && !vr.needs_attention.some(a => a.answer?.hasOtherIncomeOrAdjustments),
    '1098-VLI: older model year and interest refund flagged; not treated as other income')
  const nr = await importFiles([`${dir}json/Tax1099Nec.json`])
  const ne = nr.input.nec[0]
  check(ne?.box1a === 200 && ne.box1b === 300 && ne.box1d === 400 && ne.box3 === 500 && ne.box4 === 600 && !JSON.stringify(nr).includes('000-38-9117') && !JSON.stringify(nr).includes('Williamson'),
    '1099-NEC boxes map 1:1 into nec; the recipient TIN and address are not echoed')
  check(nr.needs_attention.some(a => /Schedule C business/.test(a.note)) && !nr.needs_attention.some(a => a.answer?.hasOtherIncomeOrAdjustments), '1099-NEC: asks for the Schedule C business; not treated as other income')
} else console.log('skip  FDX samples not downloaded (run tests/fetch_tdx_samples.sh)')

// 4. A realistic household: import, then the engine routes it
const r = await importFiles([new URL('./fixtures/household_fdx.json', import.meta.url).pathname])
check(r.input.sales.length === 4 && r.input.interest.length === 1 && r.input.mortgages.length === 1, 'household: 4 sales, 1 interest form, 1 mortgage imported')
check(r.needs_attention.some(a => /tax year 2025/.test(a.note)), 'household: a 2025 form is refused, not imported')
check(r.input.retirement?.[0]?.box1 === 1000 && r.input.retirement[0].codes.join('') === '7' && r.input.retirement[0].ira === true, 'household: the 1099-R is imported with its code and IRA box')
check(r.input.misc?.[0]?.box1 === 1200 && !r.not_used.some(n => /1099-MISC/.test(n.note)), "household: the 1099-MISC is imported (box 1 rents), not dropped")
check(r.input.nec?.[0]?.box1a === 2500, 'household: the 1099-NEC is imported into nec')
const w = r.input.w2s?.[0]
check(w && w.box1 === 85000 && w.box2 === 9000 && w.box5 === 90000 && w.stateLocalTax === 4500 && w.box12.some(c => c.code === 'W' && c.amount === 1500), 'household: W-2 boxes 1, 2, 5, 12 and state plus local tax imported')
check(r.needs_attention.some(a => /CA SDI/.test(a.note)), 'household: W-2 box 14a (CA SDI) is pointed out, not silently added to state tax')
check(!JSON.stringify(r).includes('Conrad') && !JSON.stringify(r).includes('00-6666666'), 'household: no recipient name or full employer TIN in the import result')
const rsu = r.needs_attention.find(a => a.suggest?.correctBasis === 9800)
check(!!rsu, 'household: the broker supplemental basis for the RSU sale becomes a suggestion, not an automatic change')
check(r.input.sales[3].basis === 0 && r.input.sales[3].form === '1099da', 'household: a 1099-DA basis of 0 stays 0, not blank')
const out = evaluate({ filingStatus: 'single', ...r.input, answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, anyEmployerStockSales: true, hasUnreportedWashSale: false, foreignTaxOtherConditionsConfirmed: true } })
check(out.questions.some(q => q.where === 'sales[0]' && q.answerKey === 'isEmployerStock'), 'household: the engine still asks whether the RSU sale is employer stock')
check(out.lines.find(l => l.fact === '/form1040Line1a').value === 85000 && out.flags.some(f => f.fact === '/flagsForm8889'), 'household: imported W-2 gives line 1a and the Form 8889 flag')
check(out.stops.some(s => s.fact === '/stopsMiscRentsRoyalties') && out.stops.some(s => s.fact === '/stopsHsaMissing'), 'household: 1099-MISC rents stop for Schedule E, and W-2 code W without an HSA entry stops')
const out2 = evaluate({ filingStatus: 'single', ...r.input, nec: [{ ...r.input.nec[0], selfEmploymentIncome: true }], answers: { hasOtherIncomeOrAdjustments: true } })
check(out.questions.some(q => q.where === 'nec[0]' && q.answerKey === 'selfEmploymentIncome') && out2.stops.some(s => s.fact === '/stopsNecWithoutBusiness'), 'household: the imported 1099-NEC asks whether it is self-employment and stops until a Schedule C is entered')
check(out.questions.some(q => q.where === 'retirement[0]' && q.answerKey === 'rolledOver'), 'household: the imported IRA payout still asks about a rollover')
check(out.sales.every((s, i) => s.form8949_box === null || ['A', 'D', 'A', 'J'][i] === s.form8949_box), 'household: graph Form 8949 boxes agree with the broker (A, D, A, J)')
console.log(`\n${fails ? fails + ' import checks failed.' : 'All import checks pass.'}`)
process.exit(fails ? 1 : 0)
