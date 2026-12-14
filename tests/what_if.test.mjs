// tax_what_if (mcp/what_if.mjs): scenarios run through the same engine; checked against amounts worked by hand.
import assert from 'node:assert/strict'
import { whatIf, mergePatch } from '../mcp/what_if.mjs'
import { YEAR } from './year.mjs'
const Y25 = YEAR === 2025
let n = 0
const t = async (name, f) => { await f(); n++; console.log('ok   ', name) }
const born = Y25 ? 'youBornBefore1961' : 'youBornBefore1962'
const base = (wages, extra = {}) => ({ filingStatus: 'single', w2s: [{ employer: 'E', box1: wages, box2: Math.round(wages * 0.15) }],
  answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasOtherIncomeOrAdjustments: false, [born]: false, iraSpecialCases: false, iraBasisOrConversion: false, niitOtherItems: false, amtOtherItems: false },
  deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0 }, ...extra })
const opt = { taxYear: YEAR }

await t('merge patch: objects merge, lists replace, null removes', () => {
  assert.deepEqual(mergePatch({ a: { b: 1, c: 2 }, l: [1, 2], z: 1 }, { a: { c: 3 }, l: [9], z: null }), { a: { b: 1, c: 3 }, l: [9] })
})
await t('Roth conversion sweep in the 22% bracket: each $10,000 converted adds $2,200; $0 equals the base', async () => {
  const r = await whatIf(base(90000), { rothConversion: { amounts: [0, 10000, 20000], traditionalIraValue: 100000 } }, opt)
  const [s0, s1, s2] = r.scenarios
  assert.equal(s0.totalTax, r.base.totalTax); assert.equal(s1.vsBase.totalTax, 2200); assert.equal(s2.vsBase.totalTax, 4400)
  assert.equal(s1.rateOnThisStep, 0.22); assert.equal(s2.rateOnThisStep, 0.22); assert.equal(s1.vsBase.agi, 10000)
})
await t('Pro-rata rule: $20,000 of basis in $200,000 of IRAs makes 90% of a $10,000 conversion taxable ($9,000)', async () => {
  const r = await whatIf(base(90000), { rothConversion: { amounts: [10000], traditionalIraValue: 200000, basis: 20000 } }, opt)
  assert.equal(r.scenarios[0].vsBase.agi, 9000); assert.equal(r.scenarios[0].vsBase.totalTax, 1980)
})
await t('Marginal rate on the next $1,000 includes the 3.8% NIIT above $200,000 of AGI (32% + 3.8%)', async () => {
  const r = await whatIf(base(240000), { scenarios: [{ name: 'same', patch: {} }] }, opt)
  assert.equal(r.base.marginalRateNextInterest, 0.358)
})
await t('Patch scenario: a $5,000 raise in the 22% bracket costs $1,100 of tax', async () => {
  const r = await whatIf(base(90000), { scenarios: [{ name: 'raise', patch: { w2s: [{ employer: 'E', box1: 95000, box2: 14250 }] } }] }, opt)
  assert.equal(r.scenarios[0].vsBase.totalTax, 1100); assert.equal(r.scenarios[0].vsBase.refundOrOwed, 750 - 1100)
})
await t('A change that raises new questions is reported, not guessed', async () => {
  const r = await whatIf(base(90000), { scenarios: [{ name: 'IRA payout', append: { retirement: [{ payer: 'X', ira: true, codes: '1', box1: 5000, box2a: 5000, rolledOver: 0, qcd: 0 }] } }] }, opt)
  assert.ok(r.scenarios[0].blocked.questions.length > 0)
})
await t('Conversion without the IRA value is refused (the pro-rata rule needs it)', async () => {
  await assert.rejects(whatIf(base(90000), { rothConversion: { amounts: [5000] } }, opt), /traditionalIraValue/)
})
console.log(`${n} what-if checks pass (${YEAR}).`)
