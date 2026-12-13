// Input checks, import seals, the filing receipt and its verifier.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { checkInputs } from '../mcp/input_checks.mjs'
import { seal, trace, canonical, sha256 } from '../mcp/provenance.mjs'
import { fillForms, writeFilled, verifyFilled } from '../mcp/fill_forms.mjs'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
let fails = 0, n = 0
const ok = (cond, msg) => { n++; if (!cond) { fails++; console.log('FAIL', msg) } }
const throwsLike = async (fn, re, msg) => { try { await fn(); ok(false, `${msg}: did not refuse`) } catch (e) { ok(re.test(e.message), `${msg}: wrong refusal: ${e.message.slice(0, 160)}`) } }
const clone = o => JSON.parse(JSON.stringify(o))

const S = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests', 'scenarios_2025.json'), 'utf8'))
const base = clone(S.find(s => s.name === "2025 standard deduction, not 2026's").input)
base.w2s[0] = { ...base.w2s[0], box2: 9000, box3: 100000, box4: 6200, box6: 1450 }
base.interest = [{ payer: 'Bank', box1: 800 }]
base.dividends = [{ payer: 'Fund', box1a: 1200, box1b: 900, holdingPeriodMet: true }]

// 1. Input checks
const clean = checkInputs(base, 2025)
ok(clean.impossible.length === 0 && clean.unusual.length === 0, `clean input flagged: ${JSON.stringify(clean)}`)
const imp = (mut, re, msg) => { const x = clone(base); mut(x); const c = checkInputs(x, 2025); ok(c.impossible.some(i => re.test(i.where)), `${msg}: ${JSON.stringify(c.impossible)}`) }
imp(x => { x.dividends[0].box1b = 1300 }, /dividends\[0\]\.box1b/, 'qualified over ordinary')
imp(x => { x.dividends[0].box2a = 100; x.dividends[0].box2d = 200 }, /box2d/, 'collectibles over total gain')
imp(x => { x.w2s[0].box3 = 176101 }, /w2s\[0\]\.box3/, '2025 wage base')
imp(x => { x.retirement = [{ payer: 'P', codes: '7', box1: 1000, box2a: 1500 }] }, /retirement\[0\]\.box2a/, 'taxable over gross')
imp(x => { x.socialSecurity = [{ box3: 20000, box4: 0, box5: 21000 }] }, /socialSecurity\[0\]\.box5/, 'SSA box 5 not 3 minus 4')
imp(x => { x.interest[0].box1 = -5 }, /interest\[0\]\.box1/, 'negative interest')
ok(checkInputs({ ...base, w2s: [{ ...base.w2s[0], box3: 176101 }] }, 2026).impossible.length === 0, '2026 wage base is higher, 176,101 is fine')
const odd = clone(base); odd.w2s[0].box2 = 120000
const oc = checkInputs(odd, 2025)
ok(oc.unusual.length === 1 && oc.unusual[0].id === 'w2s[0].box2>box1' && !oc.unusual[0].confirmed, `withholding over wages: ${JSON.stringify(oc.unusual)}`)
const ss = clone(base); ss.w2s[0].box4 = 7000
ok(checkInputs(ss, 2025).unusual.some(u => u.id === 'w2s[0].box4'), 'social security over-withholding is unusual')

// 2. The filler enforces them
const bad = clone(base); bad.dividends[0].box1b = 1300
await throwsLike(() => fillForms(bad), /can't be right/, 'filler refuses impossible input')
await throwsLike(() => fillForms(odd), /must confirm 1 unusual/, 'filler refuses unconfirmed unusual input')
const conf = { ...clone(odd), confirmedUnusual: ['w2s[0].box2>box1'] }
const rc = await fillForms(conf)
ok(rc.forms.length > 0 && rc.checks.unusual[0].confirmed, 'confirmed unusual input fills')

// 3. Seals on imported items
const sealed = { ...clone(base), sources: seal(base, [{ where: 'interest[0]', how: 'issuer data file', file: 'bank.json' }, { where: 'w2s[0]', how: 'issuer data file', file: 'w2.json' }]) }
const t = trace(sealed, sealed.sources)
ok(t.find(x => x.where === 'interest[0]').status.startsWith('unchanged') && t.find(x => x.where === 'dividends[0]').source === 'typed in', `trace: ${JSON.stringify(t)}`)
const edited = clone(sealed); edited.interest[0].box1 = 80
await throwsLike(() => fillForms(edited), /read from an issuer's file and then changed: interest\[0\]/, 'filler refuses an imported item edited afterward')
const forged = clone(edited); forged.sources[0].seal = sha256(canonical({ how: 'issuer data file', file: 'bank.json', item: forged.interest[0] }))
await throwsLike(() => fillForms(forged), /then changed/, 'a seal made without the key is caught')
const old = clone(sealed); old.sources[1].session = 'aaaaaaaaaaaa'
ok(trace(old, old.sources).find(x => x.where === 'w2s[0]').status.includes('earlier session'), 'seal from another session is reported, not trusted')

// 4. Receipt and verification
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'receipt-'))
const r = await fillForms(sealed)
const wrote = writeFilled(dir, r, sealed)
ok(wrote.includes('filing_receipt.json') && wrote.some(f => f.startsWith('f1040')), `wrote ${wrote}`)
const rec = JSON.parse(fs.readFileSync(path.join(dir, 'filing_receipt.json'), 'utf8'))
ok(rec.files.length === wrote.length - 1 && rec.where_numbers_came_from.length === 3 && /Not tax advice/.test(rec.what), 'receipt contents')
ok(!JSON.stringify(rec).match(/\b\d{3}-\d{2}-\d{4}\b/), 'no SSN-shaped text in the receipt')
let v = await verifyFilled(dir)
ok(v.verdict.startsWith('Matches') && v.recompute.same_lines, `fresh folder should match: ${JSON.stringify(v).slice(0, 300)}`)

const f1040 = path.join(dir, 'f1040_2025.pdf'); const keep = fs.readFileSync(f1040)
fs.writeFileSync(f1040, Buffer.concat([keep, Buffer.from('\n%edit')]))
v = await verifyFilled(dir)
ok(v.files.find(f => f.file === 'f1040_2025.pdf').status.startsWith('CHANGED') && v.verdict.startsWith('Does NOT'), 'edited PDF is caught')
fs.writeFileSync(f1040, keep)

const rp = path.join(dir, 'filing_receipt.json')
const r2 = clone(rec); r2.inputs.interest[0].box1 = 80; fs.writeFileSync(rp, JSON.stringify(r2))
v = await verifyFilled(dir)
ok(!v.inputs_intact && v.verdict.startsWith('Does NOT'), 'receipt inputs edited without updating their hash are caught')
r2.inputs_sha256 = sha256(canonical(r2.inputs)); fs.writeFileSync(rp, JSON.stringify(r2))
v = await verifyFilled(dir)
ok(v.inputs_intact && !v.recompute.same_lines && (v.recompute.differences?.length > 0 || /then changed/.test(v.recompute.error)), `receipt inputs rewritten with a new hash: lines no longer match: ${JSON.stringify(v.recompute).slice(0, 200)}`)
fs.rmSync(dir, { recursive: true })

console.log(`receipt and input checks: ${n - fails}/${n} pass`)
process.exit(fails ? 1 : 0)
