// Check 4 for the family credits layer: random households with W-2s (some with box 10 dependent care
// benefits), interest, and zero to four people who might be dependents, graph vs. tests/reference_family.py.
// The reference looks the EIC up in the printed EIC Table and works the dependent tests, Schedule 8812 and
// Form 2441 from the form text. Form 1040 line 16 (the tax) is handed over from the graph.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25 } from './year.mjs'
const N = Number(process.argv[2] || 1500)
let seed = 20261211; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = max => Math.floor(rnd() * max)
const yes = p => rnd() < p
const SS_BASE = Y25 ? 176100 : 184500
const w2 = (wages, spouse, mfj) => {
  const ss = Math.min(wages, SS_BASE)
  const w = { employer: 'E', box1: wages, box3: ss, box4: Math.round(ss * 6.2) / 100, box5: wages, box6: Math.round(wages * 1.45) / 100 }
  if (mfj) w.isSpouse = spouse
  if (yes(0.12)) w.box10 = pick([amt(3000), 5000, 7500, amt(9000)])
  return w
}
const person = () => {
  const relationship = pick(['child', 'child', 'child', 'child', 'grandchild', 'sibling', 'niece_nephew', 'parent', 'other_relative', 'household_member'])
  const age = relationship === 'parent' ? 55 + amt(40) : pick([amt(13), amt(17), amt(19), 17 + amt(8), amt(40)])
  const d = { relationship, age, taxId: pick(['ssn', 'ssn', 'ssn', 'ssn', 'itin', 'ssn_not_valid_for_work', 'none']),
    livedWithYouOverHalfYear: yes(0.85), filesJointReturn: yes(0.04), providedOverHalfOwnSupport: yes(0.08), citizenOrResident: yes(0.97),
    otherCanClaimAsQualifyingChild: false, youngerThanYou: yes(0.8), student: yes(0.5), disabled: yes(0.06),
    livedWithYouAllYear: yes(0.7), qualifyingChildOfAnother: yes(0.1), grossIncome: pick([0, amt(4000), amt(8000)]), youProvidedOverHalfSupport: yes(0.75),
    livedInUsOverHalfYear: yes(0.9) }
  if (age < 15 && yes(0.35)) d.careExpenses = pick([amt(3000), amt(8000), 2500, 6000])
  return d
}
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'hoh', 'hoh', 'mfj', 'mfj', 'mfj', 'mfs', 'qss'])
  const mfj = filingStatus === 'mfj'
  const scale = pick([12000, 25000, 45000, 70000, 120000, 260000, 450000])
  const w2s = Array.from({ length: pick([1, 1, 2, 2, 3]) }, (_, i) => w2(amt(scale), mfj && i % 2 === 1, mfj))
  const h = { id, filingStatus, w2s, dependents: Array.from({ length: pick([0, 1, 1, 2, 2, 3, 4]) }, person),
    interest: yes(0.2) ? [pick([amt(500), amt(5000), amt(20000)])] : [],
    answers: { eicFilerConditions: yes(0.92), eicChildlessAgeHome: yes(0.7) } }
  cases.push(h)
}
const outs = cases.map(c => {
  const answers = { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
    hasOtherIncomeOrAdjustments: false, youBornBefore1962: false, spouseBornBefore1962: false, schedule1AValidSsn: true,
    owesScheduleTwoPartOne: false, hasOtherNonrefundableCredits: false, ctcFilerSsn: true, eicQualifyingChildOfAnother: false, publicBenefitEligible: true,
    careProviderQualifies: true, spouseStudentOrDisabled: false, priorYearCareExpenses: false, dependentCareBenefitSpecialCases: false, ...c.answers }
  if (Y25) delete answers.publicBenefitEligible
  const out = evaluate({ filingStatus: c.filingStatus, w2s: c.w2s, dependents: c.dependents, answers,
    interest: c.interest.map(x => ({ payer: 'Bank', box1: x })),
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0, ...(c.filingStatus === 'mfs' ? { spouseItemizes: false } : {}) } })
  c.line16 = out.fact('/form1040Line16')
  return out
})
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_family.py', import.meta.url).pathname], { input: cases.map(c => JSON.stringify(c)).join('\n') })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const FAMILY_STOPS = ['eicSeparatedSpouse', 'dependentAbroad', 'careMarriedSeparate', 'careSpecialCases', 'careBenefitsBothSpouses']
const bad = []
const seen = { ctc: 0, odc: 0, eic: 0, eic3: 0, actcPartIIB: 0, care: 0, benefits: 0, taxableBenefits: 0, phaseout: 0, stops: 0, limited: 0 }
for (const [i, c] of cases.entries()) {
  const out = outs[i], want = ref[c.id], F = p => out.fact(p)
  const stops = out.stops.map(s => s.fact.replace('/stops', '')).map(s => s[0].toLowerCase() + s.slice(1)).filter(s => FAMILY_STOPS.includes(s)).sort()
  const wantStops = [...new Set(want.stops)].sort()
  if (JSON.stringify(stops) !== JSON.stringify(wantStops)) { bad.push(`#${c.id} stops: graph ${stops} ref ${wantStops}`); continue }
  if (stops.length) { seen.stops++; continue }
  const got = { l1e: F('/form1040Line1e'), care: F('/schedule3Line2'), l8: F('/schedule8812Line8'), ctc: F('/schedule8812Line14'), actc: F('/form1040Line28'),
    eic: F('/form1040Line27a'), l22: F('/form1040Line22'), n_ctc: F('/schedule8812Line4'), n_odc: F('/schedule8812Line6') }
  const diff = Object.keys(got).filter(k => got[k] !== want[k])
  if (diff.length || out.questions.length) bad.push(`#${c.id} ${c.filingStatus} ${diff.map(k => `${k}: graph ${got[k]} ref ${want[k]}`).join('; ')} q=${out.questions.map(q => q.where + '.' + q.answerKey)}`)
  if (want.n_ctc) seen.ctc++; if (want.n_odc) seen.odc++; if (want.eic) seen.eic++; if (want.eic && want.n_eic >= 3) seen.eic3++
  if (F('/schedule8812LinepartIIB')) seen.actcPartIIB++; if (want.care) seen.care++
  if (F('/form2441Line12') > 0) seen.benefits++; if (want.l1e) seen.taxableBenefits++
  if (F('/schedule8812Line11') > 0) seen.phaseout++; if (want.ctc && want.ctc < F('/schedule8812Line12')) seen.limited++
}
console.log(`  exercised: ${Object.entries(seen).map(([k, v]) => `${k} ${v}`).join(', ')}`)
console.log(`Random family-credits cross-check (${YEAR}): ${N - bad.length} of ${N} households agree with the independent reference.`)
if (bad.length) { console.log(bad.slice(0, 15).join('\n')); process.exit(1) }
