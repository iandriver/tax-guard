// The server layer, end to end over MCP: input schema, input checks, the complete flag, questions and notices.
// The random cross-checks call the engine directly with clean input, so they can't see bugs here
// (a misspelled field silently dropped, "complete" while a warning says income is missing, a warning that fires
// when it shouldn't). Part 1 replays every worked scenario through the server; part 2 pins those findings.
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')
const server = process.argv[2] || path.join(ROOT, 'mcp', 'server.mjs')   // pass mcp/server.bundle.mjs to test the package
const c = new Client({ name: 'server-layer', version: '1' })
await c.connect(new StdioClientTransport({ command: process.execPath, args: [server], env: { ...process.env, TAX_GUARD_LOCAL_BROWSER: '1' } }))
let pass = 0, fail = 0
const ok = (cond, msg) => { if (cond) pass++; else { fail++; console.log('FAIL', msg) } }
const call = async (name, args) => { const r = await c.callTool({ name, arguments: args }, undefined, { timeout: 120000 }); const t = r.content[0].text; let j = null; try { j = JSON.parse(t) } catch {} return { err: !!r.isError, t, j } }
const line = (j, f) => j?.lines?.find(l => l.fact === f)?.value

// Part 1: every scenario through the server. Checks the schema accepts each input (no drift between the server's
// field list and the engine's) and the line values that appear in the answer match.
for (const [file, year] of [['scenarios.json', 2026], ['scenarios_2025.json', 2025]]) {
  const cases = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', file)))
  let n = 0, lines = 0
  for (const s of cases) {
    const r = await call('tax1099_prepare', { ...s.input, taxYear: year })
    if (s.expect.error) { ok(r.err, `${year} ${s.name}: should be refused`); continue }
    if (r.err) { ok(false, `${year} ${s.name}: server refused the input: ${r.t.slice(0, 200)}`); continue }
    n++
    for (const [k, want] of Object.entries(s.expect)) {
      if (!k.startsWith('/')) continue
      const l = r.j.lines.find(x => x.fact === k); if (!l) continue
      lines++; ok(l.value === want, `${year} ${s.name}: ${k} got ${l.value}, want ${want}`)
    }
    if (s.expect.stops) ok(JSON.stringify(r.j.stops.map(x => x.fact).sort()) === JSON.stringify([...s.expect.stops].sort()), `${year} ${s.name}: stops`)
  }
  console.log(`${year}: ${n} scenarios accepted by the server, ${lines} line values compared`)
}

// Part 2: findings from the 2026-12-13 reviews.
const A = { hasForeignAccountOrTrust: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOutOfScopeInterestItems: false, hasOtherIncomeOrAdjustments: false,
  youBornBefore1962: false, spouseBornBefore1962: false, schedule1AValidSsn: true, owesScheduleTwoPartOne: false, hasOtherNonrefundableCredits: false, ctcFilerSsn: true,
  eicFilerConditions: true, eicQualifyingChildOfAnother: false, eicChildlessAgeHome: false, publicBenefitEligible: true, otherIncomeIncludesEarnedIncome: false, niitOtherItems: false, amtOtherItems: false }
const D = { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false }
const W2 = x => ({ employer: 'E', box1: x, box2: Math.round(x * .12), box3: x, box4: Math.round(x * .062), box5: x, box6: Math.round(x * .0145) })
const kid = { relationship: 'child', age: 8, taxId: 'ssn', livedWithYouOverHalfYear: true, filesJointReturn: false, providedOverHalfOwnSupport: false, citizenOrResident: true, otherCanClaimAsQualifyingChild: false, livedInUsOverHalfYear: true }

// A clean return is complete, with nothing to confirm and no blocking flag (the quiet case).
let r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [W2(60000)], answers: A, deductions: D })
ok(!r.err && r.j.complete === true && !r.j.input_checks.impossible.length && !r.j.input_checks.unusual.length && !r.j.flags.some(f => f.blocking), `clean W-2 return is complete and quiet: ${r.j?.not_complete_because}`)
ok(r.j.based_on_draft_irs_forms?.notice?.includes('DRAFT'), '2026 answers say they rest on draft IRS forms')
r = await call('tax1099_prepare', { filingStatus: 'single', taxYear: 2025, w2s: [W2(60000)], answers: { ...A, youBornBefore1961: false, spouseBornBefore1961: false, youBornBefore1962: undefined, spouseBornBefore1962: undefined, publicBenefitEligible: undefined }, deductions: D })
ok(!r.err && !r.j.based_on_draft_irs_forms, `2025 answers carry no draft notice ${r.t.slice(0, 150)}`)

// Misspelled names are refused, not dropped.
r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [{ wages: 60000 }], answers: A, deductions: D })
ok(r.err && /wages/.test(r.t), 'a misspelled W-2 box is refused, naming the field')
r = await call('tax1099_prepare', { filingStatus: 'single', w2: [W2(60000)], answers: A, deductions: D })
ok(r.err && /w2/.test(r.t), 'a misspelled form list is refused')
r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [W2(60000)], answers: { ...A, canBeClaimedAsDependent: false }, deductions: D })
ok(r.err && /canBeClaimedAsDependent/.test(r.t), 'an answer put in the wrong section is refused')

// The same form twice: asked about, and the return isn't complete until confirmed.
r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [W2(60000), { ...W2(60000), employer: 'E Inc.' }], answers: A, deductions: D })
ok(r.j.input_checks.unusual.some(u => u.id === 'duplicate.w2s[1]') && r.j.complete === false, 'a W-2 entered twice is flagged and blocks complete')
r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [W2(60000), W2(60000)], answers: A, deductions: D, confirmedUnusual: ['duplicate.w2s[1]'] })
ok(r.j.complete === true && line(r.j, '/form1040Line1a') === 120000, 'two identical W-2s count once the filer confirms both are real')

// 1099-NEC larger than Schedule C receipts: income is missing, so not complete (and no EIC presented as final).
const necCase = { filingStatus: 'single', nec: [{ payer: 'Client', box1a: 30000, selfEmploymentIncome: true }], businesses: [{ name: 'Biz', forProfit: true, specialCases: false, grossReceipts: 10000 }], answers: A, deductions: { ...D, form1040Line13b: 0 } }
r = await call('tax1099_prepare', necCase)
ok(r.j.complete === false && r.j.not_complete_because.some(x => /1099-NEC/.test(x)) && r.j.flags.some(f => f.blocking), '1099-NEC over Schedule C receipts keeps the return incomplete')

// Negative amounts anywhere, and blank forms.
r = await call('tax1099_prepare', { ...necCase, nec: [], businesses: [{ name: 'Biz', forProfit: true, specialCases: false, grossReceipts: -20000 }] })
ok(r.j.input_checks.impossible.some(x => x.where === 'businesses[0].grossReceipts') && r.j.complete === false, 'negative Schedule C receipts are impossible and block complete')
r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [{ employer: 'E', box2: 500 }], answers: A, deductions: D })
ok(r.j.input_checks.unusual.some(u => u.id === 'w2s[0].box1missing') && r.j.complete === false, 'a W-2 without box 1 is asked about')
r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [W2(60000)], answers: { ...A, hasCapitalLossCarryover: true, prior2025SchedDLine21: 3000, prior2025Line15: 40000, prior2025SchedDLine7: -5000, prior2025SchedDLine15: 0 }, deductions: D })
ok(r.j.input_checks.impossible.some(x => x.where === 'answers.prior2025SchedDLine21'), 'a carryover loss typed as positive is caught')

// A typed taxable income that disagrees is flagged and does not drive the tax.
r = await call('tax1099_prepare', { filingStatus: 'single', w2s: [W2(60000)], answers: { ...A, taxableIncome: 1000 }, deductions: D })
ok(r.j.flags.some(f => f.fact === '/flagsTaxableIncomeMismatch') && line(r.j, '/form1040Line16') > 4000, `typed line 15 is flagged and the tax uses the figured one (${line(r.j, '/form1040Line16')})`)

// The EIC "no valid SSN" warning stays quiet above the EIC limit when the child has an SSN.
for (const st of ['single', 'hoh', 'mfj']) {
  r = await call('tax1099_prepare', { filingStatus: st, w2s: [W2(100000)], dependents: [kid], answers: { ...A, careProviderQualifies: true, spouseStudentOrDisabled: false, priorYearCareExpenses: false }, deductions: D })
  ok(!r.err && !r.j.flags.some(f => f.fact === '/flagsEicChildWithoutSsn'), `${st} at $100,000 with an SSN child: no false SSN warning`)
}
r = await call('tax1099_prepare', { filingStatus: 'hoh', w2s: [W2(20000)], dependents: [{ ...kid, taxId: 'itin' }], answers: { ...A, careProviderQualifies: true, spouseStudentOrDisabled: false, priorYearCareExpenses: false }, deductions: D })
ok(r.j.flags.some(f => f.fact === '/flagsEicChildWithoutSsn'), 'the warning still fires for a child with an ITIN under the EIC limit')

// Import errors never quote the file.
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'sl-')), bad = path.join(tmp, 'pasted.json')
fs.writeFileSync(bad, 'SSN 123-45-6789 Jane Sample')
r = await call('tax_import_forms', { paths: [bad] })
ok(!r.t.includes('123-45-6789') && !r.t.includes('Jane'), 'a file that isn\'t JSON is reported without quoting it')

await c.close()
console.log(`server layer: ${pass} passed, ${fail} failed`)
process.exit(fail ? 1 : 0)
