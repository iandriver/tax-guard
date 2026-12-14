// Wash sale checker (mcp/wash_sales.mjs): the Pub. 550 (2025) worked examples, plus cases brokers miss.
import assert from 'node:assert/strict'
import { checkSales } from '../mcp/wash_sales.mjs'
let n = 0
const t = (name, f) => { f(); n++; console.log('ok   ', name) }
const sale = (r, id) => r.sales.find(s => s.trade === id)

t('Pub. 550 Example 1: buy back within 30 days, $250 loss disallowed, new basis $1,050', () => {
  const r = checkSales([
    { id: 'b1', date: '2026-03-02', action: 'buy', symbol: 'X', shares: 100, amount: 1000 },
    { id: 's1', date: '2026-05-01', action: 'sell', symbol: 'X', shares: 100, amount: 750, lot: 'b1', reportedWash: 250 },
    { id: 'b2', date: '2026-05-20', action: 'buy', symbol: 'X', shares: 100, amount: 800 }])
  assert.equal(sale(r, 's1').disallowed, 250); assert.equal(sale(r, 's1').washSaleFound, 0)
  assert.equal(r.carriedIntoHeldShares[0].basis, 1050)
})
t('Pub. 550 "more or less stock" Example 1: 75 of 100 shares replaced; $750 disallowed, bases $3,250 and $1,375', () => {
  const r = checkSales([
    { id: 'sep', date: '2025-09-20', action: 'buy', symbol: 'M', shares: 100, amount: 5000 },
    { id: 'd13', date: '2025-12-13', action: 'buy', symbol: 'M', shares: 50, amount: 2750 },
    { id: 'd20', date: '2025-12-20', action: 'buy', symbol: 'M', shares: 25, amount: 1125 },
    { id: 'j3', date: '2026-01-03', action: 'sell', symbol: 'M', shares: 100, amount: 4000, lot: 'sep', reportedWash: 750 }])
  const s = sale(r, 'j3'); assert.equal(s.disallowed, 750); assert.equal(s.deductibleLoss, 250)
  assert.deepEqual(r.carriedIntoHeldShares.map(l => [l.purchase, l.basis]), [['d13', 3250], ['d20', 1375]])
})
t('Pub. 550 "more or less stock" Example 2: 200 shares bought after; first 100 bought take the loss, $500 each', () => {
  const r = checkSales([
    { id: 'b0', date: '2025-09-15', action: 'buy', symbol: 'M', shares: 100, amount: 3000 },
    { id: 's', date: '2026-01-29', action: 'sell', symbol: 'M', shares: 100, amount: 2000, lot: 'b0', reportedWash: 1000 },
    ...[1, 2, 5, 6].map(d => ({ id: `f${d}`, date: `2026-02-0${d}`, action: 'buy', symbol: 'M', shares: 50, amount: 1000 }))])
  assert.equal(sale(r, 's').disallowed, 1000)
  assert.deepEqual(r.carriedIntoHeldShares.map(l => [l.purchase, l.addedToBasis]), [['f1', 500], ['f2', 500]])
})
t('Pub. 550 "loss and gain on same day": loss on the first block disallowed, gains on the others unchanged', () => {
  const r = checkSales([
    { id: 'a', date: '2025-03-01', action: 'buy', symbol: 'X', shares: 100, amount: 15800 },
    { id: 'b', date: '2025-04-01', action: 'buy', symbol: 'X', shares: 100, amount: 10000 },
    { id: 'c', date: '2025-05-01', action: 'buy', symbol: 'X', shares: 100, amount: 9500 },
    { id: 'sa', date: '2026-12-27', action: 'sell', symbol: 'X', shares: 100, amount: 12500, lot: 'a', reportedWash: 3300 },
    { id: 'sb', date: '2026-12-27', action: 'sell', symbol: 'X', shares: 100, amount: 12500, lot: 'b' },
    { id: 'sc', date: '2026-12-27', action: 'sell', symbol: 'X', shares: 100, amount: 12500, lot: 'c' },
    { id: 'j', date: '2027-01-10', action: 'buy', symbol: 'X', shares: 250, amount: 30000 }])
  assert.equal(sale(r, 'sa').disallowed, 3300); assert.equal(sale(r, 'sb').gainOrLoss, 2500); assert.equal(sale(r, 'sc').gainOrLoss, 3000)
  assert.equal(r.carriedIntoHeldShares[0].shares, 100)
})
t('Bought back in an IRA: the broker misses it, the loss is lost for good (no basis added)', () => {
  const r = checkSales([
    { id: 'b', date: '2026-01-05', action: 'buy', symbol: 'ABC', shares: 10, amount: 2000, account: 'Brokerage' },
    { id: 's', date: '2026-06-10', action: 'sell', symbol: 'ABC', shares: 10, amount: 1500, lot: 'b', account: 'Brokerage', reportedWash: 0, saleIndex: 0, term: 'short' },
    { id: 'i', date: '2026-06-25', action: 'buy', symbol: 'ABC', shares: 10, amount: 1550, account: 'Roth', accountType: 'roth_ira' }])
  const s = sale(r, 's'); assert.equal(s.washSaleFound, 500); assert.equal(s.replacements[0].lostForGood, true)
  assert.equal(r.carriedIntoHeldShares.length, 0); assert.equal(r.totals.lostForGoodInIras, 500)
  assert.deepEqual(r.salesPatch, [{ saleIndex: 0, washSaleFound: 500, washBasisAdded: 0, term: 'short' }])
  assert.ok(r.findings.some(f => f.kind === 'unreported_wash_sale' && f.rules.includes('wash.ira')))
})
t('Spouse buys in their own account: wash sale, basis and holding period move to the spouse\'s shares; their later sale needs washBasisAdded and is long-term', () => {
  const r = checkSales([
    { id: 'b', date: '2025-02-01', action: 'buy', symbol: 'ABC', shares: 10, amount: 3000 },
    { id: 's', date: '2026-01-20', action: 'sell', symbol: 'ABC', shares: 10, amount: 2000, lot: 'b', reportedWash: 0, saleIndex: 0 },
    { id: 'sp', date: '2026-02-10', action: 'buy', symbol: 'ABC', shares: 10, amount: 2100, owner: 'spouse' },
    { id: 's2', date: '2026-03-15', action: 'sell', symbol: 'ABC', shares: 10, amount: 2600, owner: 'spouse', lot: 'sp', basis: 2100, saleIndex: 1, term: 'short' }], { taxYear: 2026 })
  assert.equal(sale(r, 's').washSaleFound, 1000)
  const s2 = sale(r, 's2'); assert.equal(s2.basis, 3100); assert.equal(s2.washBasisAdded, 1000); assert.equal(s2.term, 'long'); assert.equal(s2.gainOrLoss, -500)
  assert.ok(r.findings.some(f => f.kind === 'term_mismatch' && f.trade === 's2'))
  assert.deepEqual(r.salesPatch.find(p => p.saleIndex === 1), { saleIndex: 1, washSaleFound: 0, washBasisAdded: 1000, term: 'long' })
})
t('Same account, broker reported it: nothing to add, basis already includes it', () => {
  const r = checkSales([
    { id: 'b', date: '2026-01-02', action: 'buy', symbol: 'Q', shares: 5, amount: 500 },
    { id: 's', date: '2026-02-02', action: 'sell', symbol: 'Q', shares: 5, amount: 400, lot: 'b', reportedWash: 100 },
    { id: 'b2', date: '2026-02-10', action: 'buy', symbol: 'Q', shares: 5, amount: 420 },
    { id: 's2', date: '2026-04-01', action: 'sell', symbol: 'Q', shares: 5, amount: 600, lot: 'b2', basis: 520 }])
  assert.equal(sale(r, 's').washSaleFound, 0); assert.equal(sale(r, 's2').washBasisAdded, 0)
  assert.equal(r.findings.filter(f => ['unreported_wash_sale', 'wash_basis_to_add', 'basis_mismatch'].includes(f.kind)).length, 0)
})
t('Funds grouped as identical by the filer; different symbols otherwise are not matched', () => {
  const tr = [{ id: 'b', date: '2026-01-02', action: 'buy', symbol: 'VOO', shares: 5, amount: 2500 },
    { id: 's', date: '2026-03-02', action: 'sell', symbol: 'VOO', shares: 5, amount: 2000, lot: 'b', reportedWash: 0 },
    { id: 'i', date: '2026-03-05', action: 'buy', symbol: 'IVV', shares: 5, amount: 2000 }]
  assert.equal(sale(checkSales(tr), 's').disallowed, 0)
  assert.equal(sale(checkSales(tr, { identicalGroups: [['VOO', 'IVV']] }), 's').disallowed, 500)
})
t('December loss with no January trades listed asks for them', () => {
  const r = checkSales([{ id: 'b', date: '2026-06-01', action: 'buy', symbol: 'Z', shares: 1, amount: 100 },
    { id: 's', date: '2026-12-20', action: 'sell', symbol: 'Z', shares: 1, amount: 50, lot: 'b' }])
  assert.ok(r.findings.some(f => f.kind === 'check_next_january' && f.message.includes('2027-01-19')))
})
t('A replacement share is used once: two loss sales, one buy', () => {
  const r = checkSales([
    { id: 'a', date: '2026-01-02', action: 'buy', symbol: 'K', shares: 10, amount: 1000 },
    { id: 'b', date: '2026-01-03', action: 'buy', symbol: 'K', shares: 10, amount: 1000 },
    { id: 's1', date: '2026-03-01', action: 'sell', symbol: 'K', shares: 10, amount: 800, lot: 'a', reportedWash: 0 },
    { id: 's2', date: '2026-03-02', action: 'sell', symbol: 'K', shares: 10, amount: 800, lot: 'b', reportedWash: 0 },
    { id: 'r', date: '2026-03-10', action: 'buy', symbol: 'K', shares: 10, amount: 820, account: 'Other' }])
  assert.equal(sale(r, 's1').disallowed, 200); assert.equal(sale(r, 's2').disallowed, 0)
})
t('Bad input is refused with a reason', () => {
  assert.throws(() => checkSales([{ date: '2026-02-30', action: 'buy', symbol: 'A', shares: 1, amount: 1 }]), /not a real date/)
  assert.throws(() => checkSales([{ date: '2026-02-03', action: 'short', symbol: 'A', shares: 1, amount: 1 }]), /buy or sell/)
  assert.throws(() => checkSales([{ date: '2026-02-03', action: 'sell', symbol: 'A', shares: 1, amount: 1, lot: 'nope' }]), /not the id of a buy/)
})
console.log(`${n} wash sale checks pass.`)
