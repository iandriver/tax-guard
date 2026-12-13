// Check 4 for layer 2: random households with sales, graph vs. tests/reference_sched_d.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25 } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261210; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.3) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh', 'qss'])
  const scale = pick([5000, 50000, 500000])
  const anyEmp = rnd() < 0.3
  const sales = Array.from({ length: Math.floor(rnd() * 6) }, () => {
    const form = pick(['1099b', '1099b', '1099da', 'noneSecurity', 'noneDigital'])
    const onForm = form === '1099b' || form === '1099da'
    const s = { form, term: pick(['short', 'long']), proceeds: amt(scale) }
    const blank = !onForm || rnd() < 0.2
    if (!blank) s.basis = rnd() < 0.1 ? 0 : amt(scale)
    if (onForm) s.basisReportedToIrs = !blank && rnd() < 0.7
    if (onForm && rnd() < 0.15) s.washSale = amt(scale / 10)
    if (anyEmp && form === '1099b') { s.isEmployerStock = rnd() < 0.5; if (s.isEmployerStock) s.correctBasis = amt(scale) }
    if (blank && !s.isEmployerStock) s.ownBasis = amt(scale)
    return s
  })
  const answers = { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false,
    hasUnreportedWashSale: false, hasOtherIncomeOrAdjustments: true, youBornBefore1962: false, spouseBornBefore1962: false, schedule1AOtherItems: false, anyEmployerStockSales: anyEmp, taxableIncome: amt(scale * 2, false), hasCapitalLossCarryover: rnd() < 0.25 }
  if (answers.hasCapitalLossCarryover) Object.assign(answers, { prior2025Line15: amt(scale) - scale / 5, prior2025SchedDLine21: -pick([3000, 1500, amt(3000, false)]),
    prior2025SchedDLine7: amt(scale) - scale / 2, prior2025SchedDLine15: amt(scale) - scale / 2 })
  const dividends = rnd() < 0.4 ? [{ payer: 'f', box1a: 0, box1b: 0, box2a: amt(scale / 10), holdingPeriodMet: true }] : []
  if (dividends.length && rnd() < 0.6) { const q = amt(scale / 5, false); dividends[0].box1a = q; dividends[0].box1b = q }
  const form6781 = rnd() < 0.25 ? { netGain: amt(scale) - scale / 2 } : undefined
  cases.push({ id, filingStatus, sales, dividends, answers, ...(form6781 ? { form6781 } : {}) })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_sched_d.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
let withSales = 0
for (const c of cases) {
  const { id, ...input } = c
  const out = evaluate(input)
  if (!out.scheduleDRequired) { continue }
  withSales++
  const sd = l => out.scheduleD.find(x => x.line === l)?.h
  const got = { l7: sd('7'), l15: sd('15'), l21: sd('21'), f7a: out.lines.find(l => l.fact === '/form1040Line7a').value,
    q3: out.qdcgt_worksheet ? out.qdcgt_worksheet[2].value : 0, tax: out.lines.find(l => l.fact === '/form1040Line16').value }
  const want = ref[id]
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  if (diff.length || out.questions.length || out.stops.length) bad.push(`#${id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.answerKey)} stops=${out.stops.map(s => s.fact)}`)
}
console.log(`Random sales cross-check (${YEAR}): ${withSales - bad.length} of ${withSales} households with Schedule D agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
