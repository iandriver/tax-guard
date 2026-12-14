// Random trade lists: mcp/wash_sales.mjs (lot pieces) vs. tests/reference_wash_sales.py (one share at a time).
import { execFileSync } from 'node:child_process'
import { checkSales } from '../mcp/wash_sales.mjs'
const N = Number(process.argv[2] || 1000)
let seed = 20261213; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const iso = d => new Date(Date.UTC(2026, 0, 1) + d * 86400000).toISOString().slice(0, 10)
const ACCTS = [{ owner: 'you', account: 'A', accountType: 'taxable' }, { owner: 'you', account: 'B', accountType: 'taxable' },
  { owner: 'spouse', account: 'C', accountType: 'taxable' }, { owner: 'you', account: 'R', accountType: 'roth_ira' }, { owner: 'you', account: 'K', accountType: 'other_retirement' }]
const cases = []
for (let id = 0; id < N; id++) {
  const trades = [], held = {}   // held[buyId] = shares left
  let day = Math.floor(rnd() * 20) - 200
  const n = 4 + Math.floor(rnd() * 14)
  for (let k = 0; k < n; k++) {
    day += Math.floor(rnd() * 25)
    const sym = pick(['X', 'X', 'Y'])
    const open = Object.entries(held).filter(([b, q]) => q > 0 && trades.find(t => t.id === b).symbol === sym && trades.find(t => t.id === b).date <= iso(day))
    if (open.length && rnd() < 0.45) {
      const [b, q] = pick(open), bt = trades.find(t => t.id === b), sh = 1 + Math.floor(rnd() * q)
      held[b] -= sh
      trades.push({ id: `s${k}`, date: iso(day), action: 'sell', symbol: sym, shares: sh, amount: Math.round(sh * (50 + rnd() * 100) * 100) / 100, lot: b,
        owner: bt.owner, account: bt.account, accountType: bt.accountType })
    } else {
      const a = rnd() < 0.6 ? ACCTS[0] : pick(ACCTS), sh = 1 + Math.floor(rnd() * 30)
      trades.push({ id: `b${k}`, date: iso(day), action: 'buy', symbol: sym, shares: sh, amount: Math.round(sh * (50 + rnd() * 100) * 100) / 100, ...a })
      held[`b${k}`] = sh
    }
  }
  if (trades.some(t => t.action === 'sell')) cases.push({ id, trades })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_wash_sales.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n'), maxBuffer: 64 << 20 })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []; let washes = 0, ira = 0, spouse = 0, carried = 0
const near = (a, b) => Math.abs(a - b) < 0.02
for (const c of cases) {
  const r = checkSales(c.trades, { taxYear: 2026 }), R = ref[c.id], diffs = []
  for (const [sid, want] of Object.entries(R.sells)) {
    const rows = r.sales.filter(s => s.trade === sid)
    const dis = rows.reduce((a, s) => a + (s.disallowed || 0), 0), basis = rows.reduce((a, s) => a + s.basis, 0)
    if (!near(dis, want.disallowed)) diffs.push(`${sid} disallowed ${dis} vs ${want.disallowed}`)
    if (!near(basis, want.basis)) diffs.push(`${sid} basis ${basis} vs ${want.basis}`)
    const start = rows.map(s => s.acquired).sort()[0], wantStart = new Date((want.start - 719163) * 86400000).toISOString().slice(0, 10)
    if (start !== wantStart) diffs.push(`${sid} acquired ${start} vs ${wantStart}`)
    if (want.disallowed > 0) washes++
    for (const x of rows.flatMap(s => s.replacements || [])) { if (x.lostForGood) ira++; if (x.owner === 'spouse') spouse++ }
  }
  const got = {}; for (const l of r.carriedIntoHeldShares) { carried++; got[l.purchase] = (got[l.purchase] || 0) + l.basis }
  for (const k of new Set([...Object.keys(got), ...Object.keys(R.held)])) if (!near(got[k] ?? 0, R.held[k] ?? 0)) diffs.push(`held ${k} ${got[k]} vs ${R.held[k]}`)
  if (diffs.length) bad.push(`#${c.id} ${diffs.slice(0, 4).join('; ')}`)
}
for (const b of bad.slice(0, 12)) console.log(b)
console.log(`  exercised: wash sales ${washes}, IRA replacements ${ira}, spouse replacements ${spouse}, adjusted lots still held ${carried}`)
console.log(`Random wash sale cross-check: ${cases.length - bad.length} of ${cases.length} trade lists agree with the share-by-share reference.`)
process.exit(bad.length ? 1 : 0)
