// Check 4 for the Form 8606 layer: random households with traditional IRA payouts, Roth conversions and
// after-tax basis for one or two people, graph vs. tests/reference_8606.py.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25 } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261213; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.4) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const c2 = x => Math.round(x * 100) / 100
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfj', 'hoh'])
  const people = filingStatus === 'mfj' ? ['you', 'spouse'] : ['you']
  const form8606 = {}, retirement = []
  for (const who of people) {
    const contributes = rnd() < 0.5
    const l1 = contributes ? pick([7500, 8600, 7000, amt(7500)]) : 0
    form8606[who] = { nondeductibleContributions: l1, priorBasis: rnd() < 0.5 ? amt(60000) : 0, yearEndValue: pick([0, 0, amt(20000), amt(150000), amt(900000)]) }
    if (l1 > 0) form8606[who].contributionsMadeNextYear = rnd() < 0.3 ? amt(l1) : 0
    for (let k = 0; k < pick([1, 1, 2, 3]); k++) {
      const box1 = pick([l1 || amt(7500), amt(20000), amt(120000)])
      const r = { payer: 'IRA', ira: true, codes: pick(['7', '2']), box1, box2a: box1, rolledOver: rnd() < 0.15 ? amt(box1 / 2) : 0 }
      r.qcd = r.codes === '7' && rnd() < 0.15 ? Math.min(amt(box1 - r.rolledOver), 20000) : 0
      const left = c2(box1 - r.rolledOver - r.qcd)
      // a contribution plus a payout that is not converted is a stop, so contributors convert all of it
      r.convertedToRoth = l1 > 0 || rnd() < 0.6 ? left : (rnd() < 0.5 ? amt(left) : 0)
      if (filingStatus === 'mfj') r.isSpouse8606 = who === 'spouse'
      retirement.push(r)
    }
    // layer 16: a Roth payout figured on Part III (code J early, or T without five years), with basis from the IRA basis record
    if (rnd() < 0.45) {
      const code = rnd() < 0.7 ? 'J' : 'T'
      const box1 = pick([amt(5000), amt(30000), amt(90000)])
      const r = { payer: 'Roth IRA', box1, box2a: 0, codes: code, rolledOver: rnd() < 0.1 ? amt(box1 / 2) : 0 }
      if (code === 'J') r.earlyExceptionClaimed = false; else r.rothFiveYearsMet = false
      if (filingStatus === 'mfj') r.isSpouse8606 = who === 'spouse'
      retirement.push(r)
      const f = form8606[who]
      f.rothContributionBasis = pick([0, amt(20000), amt(60000)])
      const recent = {}
      let recentTotal = 0
      if (rnd() < 0.6) for (let k = 1; k <= 4; k++) if (rnd() < 0.5) {
        const t = pick([0, amt(15000), amt(50000)]), n = pick([0, 0, amt(8000)])
        recent[String(YEAR - 5 + k)] = { taxable: t, nontaxable: n }; recentTotal += t + n
      }
      f.rothConversionBasisPrior = c2(recentTotal + pick([0, 0, amt(40000)]))
      f.hadRecentConversions = Object.keys(recent).length > 0
      if (f.hadRecentConversions) f.recentConversions = recent
    }
  }
  if (rnd() < 0.3) { const x = amt(40000); retirement.push({ payer: 'Plan', box1: x, box2a: x, codes: '7', rolledOver: 0 }) }
  cases.push({ id, filingStatus, retirement, form8606 })
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_8606.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
let trap = 0, backdoor = 0, capped = 0, couples = 0, recap = 0, roths = 0
for (const c of cases) {
  const want = ref[c.id]
  const answers = { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasOtherIncomeOrAdjustments: false, iraBasisOrConversion: true, iraSpecialCases: false, youBornBefore1962: false, spouseBornBefore1962: false }
  const out = evaluate({ filingStatus: c.filingStatus, retirement: c.retirement, form8606: c.form8606, answers,
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0 } })
  const L = f => out.lines.find(l => l.fact === f).value
  const got = { l4a: L('/form1040Line4a'), l4b: L('/form1040Line4b'), agi: L('/form1040Line11a') }
  for (const W of ['You', 'Spouse']) for (const l of ['14', '15c', '18', '25c']) got[`l${l}${W}`] = L(`/form8606${W}Line${l}`)
  for (const W of ['You', 'Spouse']) got[`f5329${W}`] = L(`/form5329${W}Line1`)
  got.s2l5 = out.fact('/schedule2Line5')
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  if (diff.length || out.questions.length || out.stops.length)
    bad.push(`#${c.id} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.where + '.' + q.answerKey)} stops=${out.stops.map(s => s.fact)}`)
  const y = c.form8606.you
  if (want.l18You > 0 && y.nondeductibleContributions > 0 && y.yearEndValue > 0) trap++
  if (y.nondeductibleContributions > 0 && y.yearEndValue === 0 && y.priorBasis === 0 && want.l18You === 0) backdoor++
  if (want.l14You === 0 && y.priorBasis + y.nondeductibleContributions > 0) capped++
  if (c.filingStatus === 'mfj') couples++
  if (want.f5329You > want.l25cYou) recap++
  if (c.retirement.some(r => r.codes === 'J' || r.codes === 'T')) roths++
}
console.log(`  exercised: pro-rata trap ${trap}, clean backdoor ${backdoor}, all basis used up ${capped}, couples ${couples}, Roth payouts (Part III) ${roths}, recapture ${recap}`)
console.log(`Random Form 8606 cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
