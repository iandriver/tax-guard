// Check 4 for layer 13: random households with W-2s, Schedules C (profits and losses, one or both spouses),
// 1099-DIVs with qualified, capital gain and section 199A dividends, carryforwards, typed AGI with health insurance
// and SEP amounts, K-1 answers and incomes above the Form 8995 threshold. Graph vs. tests/reference_layer13.py,
// which works Form 8995 from the form text. The Schedule SE deduction per person is taken from the graph (checked
// by random_se); every Form 8995 line, the deduction, the questions it depends on and the stop are compared.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, NO_FAMILY_CREDITS } from './year.mjs'
const N = Number(process.argv[2] || 1500)
let seed = 20261213; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = max => Math.floor(rnd() * max)
const yes = p => rnd() < p
const cases = []; const bad = []
const ex = { computed: 0, typed: 0, limit: 0, reit: 0, cf: 0, min400: 0, mixed: 0, adj: 0, cfBlocks400: 0 }
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'single', 'mfj', 'mfj', 'hoh', 'mfs', 'qss'])
  const mfj = filingStatus === 'mfj'
  const people = mfj ? ['you', 'spouse'] : ['you']
  const high = yes(0.15)
  const w2s = people.flatMap(p => yes(0.25) ? [] : [(() => {
    const wages = high ? 150000 + amt(filingStatus === 'mfs' ? 100000 : 150000) : amt(90000) + 1000
    const w = { employer: 'E', box1: wages, box3: Math.min(wages, YEAR === 2026 ? 184500 : 176100), box5: wages }
    if (mfj) w.isSpouse = p === 'spouse'
    return w
  })()])
  const businesses = []
  for (const p of people) {
    const n = pick([0, 1, 1, 1, 2])
    for (let j = 0; j < n; j++) {
      const loss = yes(0.2)
      const profit = loss ? -(1 + amt(8000)) : pick([amt(3000) + 1, amt(30000), amt(100000)])
      const b = { name: `B${j}`, forProfit: true, specialCases: false, grossReceipts: loss ? 500 : profit, otherExpenses: loss ? 500 - profit : 0 }
      if (mfj) b.isSpouse = p === 'spouse'
      if (loss) { b.materiallyParticipated = true; b.allAtRisk = true } else if (YEAR === 2026) b.materiallyParticipated = yes(0.8)
      businesses.push(b)
    }
  }
  const dividends = yes(0.4) ? [(() => {
    const a1 = amt(8000), b1 = amt(a1 + 1), five = yes(0.6) ? amt(a1 - b1 + 1) : 0
    const d = { payer: 'Fund', box1a: a1, box1b: b1, holdingPeriodMet: true }
    if (five) { d.box5 = five; d.box5HeldOver45Days = yes(0.7) }
    if (yes(0.3)) d.box2a = amt(3000)
    return d
  })()] : []
  const answers = { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasOtherIncomeOrAdjustments: yes(0.15), deferralsOverLimitAreCatchUp: true, youBornBefore1962: false, spouseBornBefore1962: false, ...NO_FAMILY_CREDITS,
    qbiOtherSources: yes(0.1), qbiHasCarryforward: yes(0.25), schedule1AOtherItems: false }
  if (answers.qbiHasCarryforward) { answers.qbiLossCarryforward = pick([0, amt(5000), amt(40000)]); answers.qbiReitLossCarryforward = pick([0, 0, amt(2000)]) }
  if (answers.hasOtherIncomeOrAdjustments) for (const b of businesses) if (b.grossReceipts > 500 || !b.otherExpenses) b.qbiOtherAdjustments = pick([0, amt(Math.max(1, Math.floor(b.grossReceipts / 3)))])
  const typedQbi = amt(20000)
  const input = { filingStatus, w2s, businesses, dividends, answers,
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: typedQbi, ...(filingStatus === 'mfs' ? { spouseItemizes: false } : {}) } }
  // typed AGI (other income or adjustments): first the graph's AGI without them, then less the health insurance/SEP amounts
  if (answers.hasOtherIncomeOrAdjustments) {
    const pre = evaluate({ ...input, answers: { ...answers, hasOtherIncomeOrAdjustments: false } })
    const agi0 = pre.lines.find(l => l.fact === '/form1040Line11a')?.value
    input.deductions.adjustedGrossIncome = agi0 - businesses.reduce((t, b) => t + (b.qbiOtherAdjustments || 0), 0)
  }
  const out = evaluate(input)
  const F = p => out.fact(p)
  cases.push({ id, filingStatus, w2s, answers, dividends, typedQbi, typedAgi: input.deductions.adjustedGrossIncome,
    businesses: businesses.map(b => ({ profit: (b.grossReceipts || 0) - (b.otherExpenses || 0), materiallyParticipated: b.materiallyParticipated, qbiOtherAdjustments: b.qbiOtherAdjustments })),
    seDeduction: { you: F('/scheduleSEYouLine13') ?? 0, spouse: F('/scheduleSESpouseLine13') ?? 0 }, out })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_layer13.py', import.meta.url).pathname],
  { input: cases.map(({ out, ...c }) => JSON.stringify(c)).join('\n'), env: { ...process.env, TAX_YEAR: String(YEAR) } })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
for (const c of cases) {
  const want = ref[c.id], out = c.out, F = p => out.fact(p), diff = []
  const otherStops = out.stops.map(s => s.fact).filter(s => s !== '/stopsQbiMinimumMixed')
  if (otherStops.length) { diff.push(`unexpected stops ${otherStops}`) }
  const qStop = out.stops.some(s => s.fact === '/stopsQbiMinimumMixed')
  if (qStop !== want.stops.includes('/stopsQbiMinimumMixed')) diff.push(`stop graph ${qStop} ref ${want.stops}`)
  if (F('/form8995Computed') !== want.computed) diff.push(`computed graph ${F('/form8995Computed')} ref ${want.computed}`)
  if (!qStop) {
    if (F('/form1040Line13b') !== want.line13b) diff.push(`13b graph ${F('/form1040Line13b')} ref ${want.line13b}`)
    for (const [l, v] of Object.entries(want.lines || {})) if (F(`/form8995Line${l}`) !== v) diff.push(`line ${l}: graph ${F(`/form8995Line${l}`)} ref ${v}`)
    if (out.questions.length) diff.push(`questions ${out.questions.map(q => q.where + '.' + q.answerKey)}`)
  }
  for (const f of ['/flagsQbiTyped', '/flagsQbiCarryforward', '/flagsQbiMinimumCarryforward']) if (out.flags.some(x => x.fact === f) !== want.flags.includes(f)) diff.push(`flag ${f}`)
  if (diff.length) bad.push(`#${c.id} ${diff.join('; ')}`)
  ex.computed += want.computed; ex.typed += !want.computed; ex.limit += !!want.lines && want.lines['14'] < want.lines['10']
  ex.reit += !!want.lines && want.lines['6'] > 0; ex.cf += want.flags.includes('/flagsQbiCarryforward'); ex.min400 += !!want.lines && want.lines['16'] === 400 && want.lines['15'] < 400
  ex.cfBlocks400 += want.flags.includes('/flagsQbiMinimumCarryforward')
  ex.mixed += qStop; ex.adj += c.businesses.some(b => b.qbiOtherAdjustments > 0) && want.computed
}
console.log(`  exercised: ${Object.entries(ex).map(([k, v]) => `${k} ${v}`).join(', ')}`)
console.log(`Random QBI (Form 8995) cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
