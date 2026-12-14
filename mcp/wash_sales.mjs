// Wash sale and basis checker (tool tax_check_sales).
//
// A broker reports a wash sale (1099-B box 1g) only when the replacement shares were bought in the same account with the
// same CUSIP (rule wash.broker_scope). Buying back in another account, a spouse's account or an IRA is still a wash sale,
// and the filer has to find it. Dated trades across accounts don't fit the Fact Graph, so this module works from a trade
// list and hands its amounts back as sale inputs (washSaleFound, washBasisAdded, term) for tax1099_prepare.
//
// What it does, per Pub. 550 chapter 4 "Wash Sales":
//   - 61-day window: replacements bought 30 days before through 30 days after a loss sale (wash.window)
//   - replacements in any account of the filer or spouse, IRAs included (wash.spouse, wash.ira)
//   - more or fewer shares bought than sold: match share for share, earliest purchase first; each purchased share
//     replaces at most one sold share (wash.matching)
//   - disallowed loss added to the replacement shares' basis, and the sold shares' holding period added to theirs;
//     for IRA replacements the loss is lost for good (wash.basis_holding, wash.ira)
//   - each lot checked on its own: a loss on one block is not netted against gains on others sold the same day (wash.same_day)
//   - basis checks: the basis the broker shows vs. purchase cost plus carried-in wash losses; holding period vs. the term typed
// What it does not do: decide which securities are substantially identical (same symbol, or groups the filer gives;
// wash.substantially_identical), short sales, options (enter an option to buy as a buy of the underlying shares if the
// filer decides it counts), dealers (wash.dealer).

export const WASH_RULES = ['wash.window', 'wash.matching', 'wash.basis_holding', 'wash.ira', 'wash.spouse', 'wash.broker_scope',
  'wash.same_day', 'wash.substantially_identical', 'wash.dealer', 'sale.wash_found', 'sale.wash_basis', 'sale.holding_period']

const DAY = 86400000
const c2 = x => Math.round(x * 100) / 100
const ACCOUNT_TYPES = ['taxable', 'ira', 'roth_ira', 'other_retirement']
const isIra = t => t === 'ira' || t === 'roth_ira'

function day(s, where) {
  if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(s)) throw new Error(`${where}: date must be YYYY-MM-DD`)
  const t = Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10))
  if (new Date(t).toISOString().slice(0, 10) !== s) throw new Error(`${where}: ${s} is not a real date`)
  return t / DAY
}
const iso = d => new Date(d * DAY).toISOString().slice(0, 10)
// Long-term means held more than 1 year: sold after the one-year anniversary of the day acquired (sale.holding_period).
function isLong(acquired, sold) {
  const a = new Date(acquired * DAY), anniv = Date.UTC(a.getUTCFullYear() + 1, a.getUTCMonth(), a.getUTCDate()) / DAY
  return sold > anniv
}

/**
 * trades: [{ id?, date, action: 'buy'|'sell', symbol, shares, amount, account?, accountType?, owner?,
 *            lot? (sell: id of the buy it sells), acquired? (sell: date acquired when the buy isn't listed),
 *            basis? (sell: broker's basis, 1099-B box 1e), reportedWash? (sell: box 1g), saleIndex? (sell: index in the
 *            return's sales list), term? (sell: 'short'|'long' as typed on the return) }]
 * opts: { taxYear, identicalGroups: [['VOO', 'IVV'], ...] }
 */
export function checkSales(trades, opts = {}) {
  const taxYear = opts.taxYear ?? 2026
  if (!Array.isArray(trades) || !trades.length) throw new Error('trades must be a non-empty list')
  const group = {}
  for (const [i, g] of (opts.identicalGroups || []).entries()) for (const s of g) {
    const k = String(s).toUpperCase(); if (group[k] !== undefined) throw new Error(`${k} is in more than one identicalGroups entry`); group[k] = `group${i}`
  }
  const keyOf = s => group[String(s).toUpperCase()] ?? String(s).toUpperCase()
  const ids = new Set()
  const T = trades.map((t, i) => {
    const where = `trades[${i}]`
    if (!['buy', 'sell'].includes(t.action)) throw new Error(`${where}: action must be buy or sell (short sales and option writing aren't covered)`)
    if (!t.symbol) throw new Error(`${where}: symbol is needed`)
    const shares = Number(t.shares), amount = Number(t.amount)
    if (!(shares > 0)) throw new Error(`${where}: shares must be more than 0`)
    if (!(amount >= 0)) throw new Error(`${where}: amount (${t.action === 'buy' ? 'total cost with fees' : 'proceeds after fees'}) must be 0 or more`)
    const accountType = t.accountType ?? 'taxable'
    if (!ACCOUNT_TYPES.includes(accountType)) throw new Error(`${where}: accountType must be one of ${ACCOUNT_TYPES.join(', ')}`)
    const owner = t.owner ?? 'you'
    if (!['you', 'spouse'].includes(owner)) throw new Error(`${where}: owner must be you or spouse`)
    const id = t.id !== undefined ? String(t.id) : `#${i}`
    if (ids.has(id)) throw new Error(`${where}: id ${id} is used twice`); ids.add(id)
    for (const k of ['basis', 'reportedWash']) if (t[k] !== undefined && !(Number(t[k]) >= 0)) throw new Error(`${where}: ${k} must be 0 or more`)
    if (t.term !== undefined && !['short', 'long'].includes(t.term)) throw new Error(`${where}: term must be short or long`)
    return { ...t, i, id, where, date: day(t.date, where), acquiredDay: t.acquired ? day(t.acquired, `${where}.acquired`) : null,
      shares, amount, accountType, owner, account: t.account ?? `${owner} ${accountType}`, key: keyOf(t.symbol) }
  })
  for (const t of T) if (t.lot !== undefined && !T.some(b => b.action === 'buy' && b.id === String(t.lot))) throw new Error(`${t.where}: lot ${t.lot} is not the id of a buy in the list`)

  // Lots: one per buy, split as shares are sold or receive a wash sale adjustment. A lot piece keeps its purchase order
  // (seq), its own basis and holding-period start, and how many of its shares can still replace a sold share.
  const lots = T.filter(t => t.action === 'buy').map(t => ({ buy: t, seq: t.i, date: t.date, start: t.date, shares: t.shares,
    basis: t.amount, cost: t.amount, washAdded: 0, washAddedSameAccount: 0, held: t.shares, replAvail: t.shares, washFrom: [] }))
  const findings = [], results = [], salesPatch = []
  const sells = T.filter(t => t.action === 'sell').sort((a, b) => a.date - b.date || a.i - b.i)

  const take = (lot, n) => {   // split n shares off a lot piece (same purchase), returning the new piece
    if (n >= lot.shares - 1e-9) return lot
    const f = n / lot.shares
    const part = { ...lot, shares: n, basis: lot.basis * f, cost: lot.cost * f, washAdded: lot.washAdded * f, washAddedSameAccount: lot.washAddedSameAccount * f,
      held: lot.held * f, replAvail: Math.min(lot.replAvail, n), washFrom: [...lot.washFrom] }
    lot.shares -= n; lot.basis -= part.basis; lot.cost -= part.cost; lot.washAdded -= part.washAdded; lot.washAddedSameAccount -= part.washAddedSameAccount
    lot.held -= part.held; lot.replAvail = Math.max(lot.replAvail - part.replAvail, 0)
    lots.splice(lots.indexOf(lot), 0, part)   // the first n shares come first, so share order stays the purchase order
    return part
  }

  for (const s of sells) {
    if (s.accountType !== 'taxable') {   // sales inside an IRA have no gain or loss on the return
      for (const l of soldPieces(s)) { l.held -= l.shares; l.shares = 0; l.replAvail = 0 }
      continue
    }
    const pieces = soldPieces(s)
    const known = pieces.reduce((a, l) => a + l.shares, 0)
    const blocks = pieces.map(l => ({ lot: l, shares: l.shares }))
    if (known < s.shares - 1e-9) blocks.push({ lot: null, shares: s.shares - known })   // shares bought before the list starts
    for (const [bi, b] of blocks.entries()) {
      const f = b.shares / s.shares
      const proceeds = s.amount * f
      const brokerBasis = s.basis !== undefined ? Number(s.basis) * f : null
      const ourBasis = b.lot ? b.lot.basis : null
      const basis = ourBasis ?? brokerBasis
      const start = b.lot ? b.lot.start : s.acquiredDay
      const r = { trade: s.id, date: iso(s.date), symbol: s.symbol, shares: c2(b.shares), proceeds: c2(proceeds),
        basis: basis === null ? null : c2(basis), basisFrom: b.lot ? `purchase ${b.lot.buy.id}${b.lot.washAdded ? ' plus carried-in wash sale loss' : ''}` : brokerBasis !== null ? 'broker (box 1e)' : null,
        acquired: start === null ? null : iso(start), term: start === null ? null : isLong(start, s.date) ? 'long' : 'short' }
      if (b.lot) { b.lot.held -= b.lot.shares; b.lot.shares = 0; b.lot.replAvail = 0 }
      if (basis === null) {
        findings.push({ kind: 'missing_basis', trade: s.id, rules: ['sale.missing_basis'], message: `${s.symbol} sold ${r.date}: no basis. Give the purchase (as a buy with lot) or the broker's box 1e.` })
        r.loss = null; results.push(r); continue
      }
      r.gainOrLoss = c2(proceeds - basis)
      const loss = basis - proceeds
      r.disallowed = 0; r.replacements = []
      if (loss > 0.005) {
        // Candidates: purchases of identical shares in the 61-day window, by anyone on the return, in any account,
        // not the shares being sold, with shares not already used as replacements; earliest first.
        let need = b.shares
        const cands = lots.filter(l => l.buy.key === s.key && Math.abs(l.date - s.date) <= 30 && l.replAvail > 1e-9 && !pieces.includes(l))
          .sort((a, c) => a.seq - c.seq || lots.indexOf(a) - lots.indexOf(c))
        for (const c of cands) {
          if (need <= 1e-9) break
          if (c.buy.accountType === 'other_retirement') {
            findings.push({ kind: 'retirement_plan_replacement', trade: s.id, rules: ['wash.ira'], message: `${s.symbol} was bought ${iso(c.date)} in a retirement plan that is not an IRA (${c.buy.account}). Pub. 550 names IRAs and Roth IRAs; whether a 401(k) or similar purchase counts is a question for a tax professional. Not counted.` })
            continue
          }
          const n = Math.min(need, c.replAvail)
          const share = loss * n / b.shares
          const piece = take(c, n)   // a piece's shares are either all still free to replace or all used, so the first n are free
          piece.replAvail = 0
          const ira = isIra(c.buy.accountType)
          const sameAccount = c.buy.account === s.account && c.buy.owner === s.owner && String(c.buy.symbol).toUpperCase() === String(s.symbol).toUpperCase()
          if (!ira) {
            piece.basis += share; piece.washAdded += share; if (sameAccount) piece.washAddedSameAccount += share
            if (start !== null) piece.start = Math.min(piece.start, piece.date - (s.date - start))
            piece.washFrom.push(s.id)
          }
          r.replacements.push({ trade: c.buy.id, date: iso(c.date), account: c.buy.account, accountType: c.buy.accountType, owner: c.buy.owner, shares: c2(n),
            disallowed: c2(share), ...(ira ? { lostForGood: true } : { addedToBasis: c2(share) }), brokerCanSee: sameAccount })
          r.disallowed += share; need -= n
        }
        r.disallowed = c2(r.disallowed)
        r.deductibleLoss = c2(loss - r.disallowed)
      }
      // What the broker should have reported (same account and symbol) vs. what it did.
      const sameAcct = r.replacements.filter(x => x.brokerCanSee).reduce((a, x) => a + x.disallowed, 0)
      const reported = s.reportedWash !== undefined ? Number(s.reportedWash) * f : null
      r.reportedWash = reported === null ? null : c2(reported)
      const assumed = reported === null ? sameAcct : reported
      r.washSaleFound = c2(Math.max(r.disallowed - assumed, 0))
      if (reported === null && r.disallowed > 0) findings.push({ kind: 'box_1g_not_given', trade: s.id, rules: ['wash.broker_scope'],
        message: `${s.symbol} sold ${r.date}: box 1g not given, so the checker assumed the broker reported the same-account part ($${c2(sameAcct)}). Check the 1099-B.` })
      if (reported !== null && reported > r.disallowed + 0.5) findings.push({ kind: 'broker_reported_more', trade: s.id, rules: ['wash.broker_scope', 'sale.wash_found'],
        message: `${s.symbol} sold ${r.date}: the broker reported $${c2(reported)} of wash sale loss but the trades listed explain $${r.disallowed}. The broker may have matched purchases not in the list. If the lower amount is right, Form 8949 needs a statement explaining the difference.` })
      if (r.washSaleFound > 0) findings.push({ kind: 'unreported_wash_sale', trade: s.id, rules: ['wash.broker_scope', 'sale.wash_found', ...(r.replacements.some(x => x.lostForGood) ? ['wash.ira'] : []), ...(r.replacements.some(x => x.owner !== s.owner) ? ['wash.spouse'] : [])],
        message: `${s.symbol} sold ${r.date}: $${r.washSaleFound} of the loss is a wash sale the broker didn't report (replacement bought ${r.replacements.filter(x => !x.brokerCanSee).map(x => `${x.date} in ${x.account}`).join(', ')}). Enter it as washSaleFound.` })
      // Carried-in wash losses the broker can't know about belong in this sale's basis.
      r.washBasisAdded = 0
      if (b.lot && b.lot.washAdded > 0.005) {
        const unseen = b.lot.washAdded - b.lot.washAddedSameAccount
        if (brokerBasis !== null) {
          const gap = basis - brokerBasis
          r.washBasisAdded = c2(Math.max(Math.min(gap, b.lot.washAdded), 0))
          if (Math.abs(gap - unseen) > 0.5 && Math.abs(gap) > 0.5 && Math.abs(gap - b.lot.washAdded) > 0.5) findings.push({ kind: 'basis_mismatch', trade: s.id, rules: ['sale.wash_basis'],
            message: `${s.symbol} sold ${r.date}: the broker's basis $${c2(brokerBasis)} differs from cost plus carried-in wash sale loss ($${c2(basis)}) by an amount the wash sales don't explain. Check the purchase cost.` })
        } else r.washBasisAdded = c2(unseen)
        if (r.washBasisAdded > 0) findings.push({ kind: 'wash_basis_to_add', trade: s.id, rules: ['sale.wash_basis', 'wash.basis_holding'],
          message: `${s.symbol} sold ${r.date}: $${r.washBasisAdded} of disallowed loss from ${b.lot.washFrom.join(', ')} belongs in this sale's basis and the broker's basis leaves it out. Enter it as washBasisAdded.` })
      } else if (b.lot && brokerBasis !== null && Math.abs(brokerBasis - basis) > 0.5) {
        findings.push({ kind: 'basis_mismatch', trade: s.id, rules: ['sale.missing_basis'],
          message: `${s.symbol} sold ${r.date}: the broker's basis $${c2(brokerBasis)} differs from the purchase cost $${c2(basis)}. If the shares came from an employer plan, see sale.employer_stock_basis; otherwise check which lot was sold.` })
      }
      if (s.term && r.term && s.term !== r.term) findings.push({ kind: 'term_mismatch', trade: s.id, rules: ['sale.holding_period', 'wash.basis_holding'],
        message: `${s.symbol} sold ${r.date}: typed as ${s.term}-term, but held from ${r.acquired}${b.lot && b.lot.start < b.lot.date ? ' (including the holding period carried in from a wash sale)' : ''}, which is ${r.term}-term.` })
      results.push(r)
      if (s.saleIndex !== undefined && new Date(s.date * DAY).getUTCFullYear() === taxYear) {
        const p = salesPatch.find(x => x.saleIndex === s.saleIndex) || (salesPatch.push({ saleIndex: s.saleIndex, washSaleFound: 0, washBasisAdded: 0 }), salesPatch.at(-1))
        p.washSaleFound = c2(p.washSaleFound + r.washSaleFound); p.washBasisAdded = c2(p.washBasisAdded + r.washBasisAdded)
        if (r.term && bi === blocks.length - 1) p.term = r.term
      }
    }
  }

  function soldPieces(s) {   // the lot pieces this sale sells: the named lot, else first in, first out in that account
    let pool = lots.filter(l => l.shares > 1e-9 && l.date <= s.date && l.buy.key === s.key && l.buy.account === s.account && l.buy.owner === s.owner)
    if (s.lot !== undefined) pool = pool.filter(l => l.buy.id === String(s.lot))
    else if (s.acquiredDay !== null) pool = pool.filter(l => l.date === s.acquiredDay)
    const out = []; let need = s.shares
    for (const l of [...pool]) { if (need <= 1e-9) break; const p = take(l, Math.min(need, l.shares)); out.push(p); need -= p.shares }
    if (s.lot !== undefined && need > 1e-9) throw new Error(`${s.where}: sells ${s.shares} shares of lot ${s.lot}, but only ${s.shares - need} are left in it`)
    return out
  }

  // Year-end: a loss sale near either end of the year looks into the other year.
  const inYear = results.filter(r => +r.date.slice(0, 4) === taxYear)
  const lastTrade = Math.max(...T.map(t => t.date)), firstTrade = Math.min(...T.map(t => t.date))
  const lateLoss = inYear.filter(r => r.gainOrLoss < 0 && day(r.date, '') + 30 > lastTrade && day(r.date, '') >= day(`${taxYear}-12-01`, ''))
  if (lateLoss.length) findings.push({ kind: 'check_next_january', rules: ['wash.window'], message: `Loss sales on ${[...new Set(lateLoss.map(r => r.date))].join(', ')} have a window that runs into ${taxYear + 1}, past the last trade listed (${iso(lastTrade)}). List any purchases through ${iso(Math.max(...lateLoss.map(r => day(r.date, ''))) + 30)}, in every account.` })
  const earlyLoss = inYear.filter(r => r.gainOrLoss < 0 && day(r.date, '') - 30 < firstTrade && day(r.date, '') <= day(`${taxYear}-01-31`, ''))
  if (earlyLoss.length) findings.push({ kind: 'check_prior_december', rules: ['wash.window'], message: `Loss sales on ${[...new Set(earlyLoss.map(r => r.date))].join(', ')} have a window that starts in ${taxYear - 1}, before the first trade listed. List any purchases from ${iso(Math.min(...earlyLoss.map(r => day(r.date, ''))) - 30)} on.` })

  // Lots still held that carry a wash sale adjustment: next year's sale needs it.
  const carried = lots.filter(l => l.shares > 1e-9 && l.washAdded > 0.005).map(l => ({ purchase: l.buy.id, symbol: l.buy.symbol, account: l.buy.account,
    shares: c2(l.shares), cost: c2(l.cost), addedToBasis: c2(l.washAdded), basis: c2(l.basis), holdingPeriodStarts: iso(l.start), from: l.washFrom }))
  const lostForGood = c2(results.flatMap(r => r.replacements || []).filter(x => x.lostForGood).reduce((a, x) => a + x.disallowed, 0))
  const yr = r => +r.date.slice(0, 4) === taxYear
  return {
    taxYear,
    totals: { lossSales: results.filter(r => yr(r) && r.gainOrLoss < 0).length, disallowed: c2(results.filter(yr).reduce((a, r) => a + (r.disallowed || 0), 0)),
      washSaleFound: c2(results.filter(yr).reduce((a, r) => a + (r.washSaleFound || 0), 0)), washBasisAdded: c2(results.filter(yr).reduce((a, r) => a + (r.washBasisAdded || 0), 0)), lostForGoodInIras: lostForGood },
    sales: results, salesPatch, carriedIntoHeldShares: carried, findings,
    assumptions: ['Substantially identical = same symbol, or symbols grouped in identicalGroups (rule wash.substantially_identical).',
      'The filer is not a dealer in securities (wash.dealer).', 'Sales without a lot or acquired date sell the earliest shares in that account first.',
      'Shares already sold are not used as replacements for a later sale; unsold shares from the same purchase as the shares sold are.'],
  }
}
