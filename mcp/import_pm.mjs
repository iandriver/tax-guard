// Read a prediction-market platform's profit-and-loss or trade-history export (CSV) into the totals the
// comparison needs: wins, losses, the part held over a year, and how many rows were used.
// Platforms don't publish a standard layout, so columns are matched by name, and anything unclear is
// reported rather than guessed. Not yet tested on real exports: check the totals against the
// platform's own yearly statement.
import fs from 'node:fs'

export function parseCsv(text) {
  const rows = []; let row = [], cell = '', q = false
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (q) { if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++ } else if (ch === '"') q = false; else cell += ch; continue }
    if (ch === '"') q = true
    else if (ch === ',') { row.push(cell); cell = '' }
    else if (ch === '\n' || ch === '\r') { if (ch === '\r' && text[i + 1] === '\n') i++; row.push(cell); rows.push(row); row = []; cell = '' }
    else cell += ch
  }
  if (cell !== '' || row.length) { row.push(cell); rows.push(row) }
  return rows.filter(r => r.some(c => c.trim() !== ''))
}

// Column names, first match wins (lower case, compared after removing spaces, _ and -)
const COLS = {
  pnl: ['realizedpnl', 'realizedprofit', 'pnl', 'profitloss', 'profitandloss', 'netprofit', 'gainloss', 'realizedgainloss', 'profit'],
  cost: ['cost', 'costbasis', 'basis', 'totalcost', 'amountpaid', 'entrycost'],
  proceeds: ['proceeds', 'payout', 'settlementamount', 'amountreceived', 'revenue', 'exitvalue'],
  fees: ['fees', 'fee', 'totalfees', 'tradingfees', 'commission'],
  opened: ['opendate', 'opened', 'datebought', 'buydate', 'entrydate', 'dateacquired', 'acquired'],
  closed: ['closedate', 'closed', 'settledate', 'settlementdate', 'datesold', 'selldate', 'exitdate', 'resolvedate', 'expirationdate'],
  market: ['market', 'ticker', 'event', 'title', 'contract', 'description', 'marketname'],
  category: ['category', 'series', 'eventtype', 'type'],
}
const key = s => s.toLowerCase().replace(/[\s_\-()$]/g, '')
const money = s => { if (s === undefined) return null; const t = String(s).trim(); if (!t) return null
  const neg = /^\(.*\)$/.test(t) || /^-/.test(t.replace(/[$\s]/g, '')); const v = Number(t.replace(/[^0-9.]/g, '')); return Number.isFinite(v) ? (neg ? -v : v) : null }

export function readStatement(text, { year } = {}) {
  const rows = parseCsv(text)
  if (rows.length < 2) throw new Error('No data rows found in the CSV')
  const head = rows[0].map(key)
  const col = {}
  for (const [k, names] of Object.entries(COLS)) { const i = names.map(n => head.indexOf(n)).find(i => i >= 0); if (i !== undefined) col[k] = i }
  const notes = []
  if (col.pnl === undefined && (col.cost === undefined || col.proceeds === undefined))
    throw new Error(`Can't find a profit-and-loss column, or both cost and proceeds columns. ${(h => h.every(c => c.length <= 40 && !/\d{3}/.test(c)) ? `Columns seen: ${h.join(', ')}` : `The first row has ${h.length} cells and doesn't look like column names (not shown, in case it holds personal details).`)(rows[0])}`)
  if (col.pnl === undefined) notes.push(`Profit figured as proceeds minus cost${col.fees !== undefined ? ' minus fees' : ''} for each row.`)
  else notes.push(`Used the "${rows[0][col.pnl]}" column as each row's profit or loss (Kalshi says its statement already includes fees; check yours).`)
  const t = { wins: 0, losses: 0, longTerm: { wins: 0, losses: 0 } }
  let used = 0, skipped = 0, noDates = 0, otherYear = 0
  const cats = {}
  for (const r of rows.slice(1)) {
    let p = col.pnl !== undefined ? money(r[col.pnl]) : (money(r[col.proceeds]) ?? 0) - (money(r[col.cost]) ?? 0) - (money(r[col.fees]) ?? 0)
    if (p === null || (col.pnl === undefined && money(r[col.proceeds]) === null && money(r[col.cost]) === null)) { skipped++; continue }
    const closed = col.closed !== undefined ? new Date(r[col.closed]) : null
    if (year && closed && !isNaN(closed) && closed.getUTCFullYear() !== year) { otherYear++; continue }
    const opened = col.opened !== undefined ? new Date(r[col.opened]) : null
    const long = opened && closed && !isNaN(opened) && !isNaN(closed) && (closed - opened) > 366 * 86400e3 &&
      new Date(Date.UTC(opened.getUTCFullYear() + 1, opened.getUTCMonth(), opened.getUTCDate())) < closed
    if (!(opened && closed && !isNaN(opened) && !isNaN(closed))) noDates++
    p = Math.round(p * 100) / 100
    if (p > 0) { t.wins += p; if (long) t.longTerm.wins += p } else if (p < 0) { t.losses -= p; if (long) t.longTerm.losses -= p }
    if (col.category !== undefined) { const c = (r[col.category] || 'unlabeled').trim() || 'unlabeled'; cats[c] = (cats[c] || 0) + p }
    used++
  }
  for (const k of ['wins', 'losses']) { t[k] = Math.round(t[k] * 100) / 100; t.longTerm[k] = Math.round(t.longTerm[k] * 100) / 100 }
  if (noDates) notes.push(`${noDates} row(s) had no usable open and close dates and were counted as held one year or less.`)
  if (otherYear) notes.push(`${otherYear} row(s) closed in another year were left out.`)
  if (skipped) notes.push(`${skipped} row(s) had no amount and were skipped.`)
  notes.push('Contracts still open on December 31 are not in a closed-trade export: ask the filer for their year-end value if the section 1256 reading matters.')
  return { contracts: t, rows_used: used, by_category: col.category !== undefined ? cats : undefined, columns_used: Object.fromEntries(Object.entries(col).map(([k, i]) => [k, rows[0][i]])), notes,
    how_to_use: 'Read the totals back to the filer and compare them with the platform\'s own yearly statement before using them. Then call tax_prediction_markets with these contracts.' }
}

export function readStatementFiles(paths, opts) {
  const parts = paths.map(p => ({ file: p.split('/').pop(), ...readStatement(fs.readFileSync(p, 'utf8'), opts) }))
  const sum = { wins: 0, losses: 0, longTerm: { wins: 0, losses: 0 } }
  for (const p of parts) { sum.wins += p.contracts.wins; sum.losses += p.contracts.losses; sum.longTerm.wins += p.contracts.longTerm.wins; sum.longTerm.losses += p.contracts.longTerm.losses }
  for (const k of ['wins', 'losses']) { sum[k] = Math.round(sum[k] * 100) / 100; sum.longTerm[k] = Math.round(sum.longTerm[k] * 100) / 100 }
  return { contracts: sum, files: parts }
}
