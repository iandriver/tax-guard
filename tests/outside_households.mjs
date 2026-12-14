// Random households for the outside check (tests/outside_taxcalc.py): our answers, as JSON on stdout.
// Each household mixes wages, interest, dividends, capital gain distributions, Social Security (filers 70 years old),
// self-employment (Schedule C from a 1099-NEC), itemized deductions (state tax, property tax, mortgage, cash gifts)
// and children under 17 (child tax credit, additional child tax credit, EIC). TAX_YEAR picks the year.
import { evaluate, YEAR } from './year.mjs'
const N = Number(process.argv[2] || 1500)
let seed = Number(process.argv[3] || 7); const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const base = YEAR === 2025 ? 176100 : 184500
const out = []
for (let id = 0; id < N; id++) {
  const st = pick(['single', 'mfj', 'mfs', 'hoh'])
  const scale = pick([20000, 40000, 90000, 250000, 700000])
  const kids = st === 'hoh' ? 1 + Math.floor(rnd() * 3) : st !== 'mfs' && rnd() < 0.35 ? Math.floor(rnd() * 4) : 0   // MFS with an EIC child stops (separated-spouse rule)
  const old = rnd() < 0.25, age = old ? 70 : 40
  const w = old && rnd() < 0.6 ? 0 : Math.round(rnd() * scale), ws = st === 'mfj' && rnd() < 0.5 ? Math.round(rnd() * scale / 2) : 0
  const intr = rnd() < 0.5 ? Math.round(rnd() * scale / 10) : 0
  const div = rnd() < 0.4 ? Math.round(rnd() * scale / 5) : 0, qd = Math.round(div * rnd())
  const cg = rnd() < 0.3 ? Math.round(rnd() * scale / 3) : 0
  const ss = old ? Math.round(10000 + rnd() * 40000) : 0
  const se = rnd() < 0.3 ? Math.round(rnd() * scale / 2) : 0
  const itemize = rnd() < 0.4
  const salt = itemize ? Math.round(rnd() * 30000) : 0, prop = itemize ? Math.round(rnd() * 15000) : 0
  const mort = itemize && rnd() < 0.7 ? Math.round(rnd() * 30000) : 0
  const gifts = itemize || rnd() < 0.3 ? Math.round(rnd() * 0.25 * (w + ws + intr + div)) : 0   // under the 60% limit, which stops
  const kidAges = Array.from({ length: kids }, () => Math.floor(rnd() * 17))
  const W2 = (x, sp) => ({ isSpouse: sp, box1: x, box2: Math.round(x * .12), box3: Math.min(x, base), box4: Math.round(Math.min(x, base) * .062), box5: x, box6: Math.round(x * .0145 + Math.max(0, x - 200000) * .009) })
  const input = { filingStatus: st,
    w2s: [w ? W2(w, false) : null, ws ? W2(ws, true) : null].filter(Boolean),
    interest: intr ? [{ payer: 'b', box1: intr }] : [],
    dividends: (div || cg) ? [{ payer: 'f', box1a: div, box1b: qd, box2a: cg, holdingPeriodMet: true }] : [],
    ...(ss ? { socialSecurity: [{ form: 'ssa', box3: ss, box4: 0, box5: ss }] } : {}),
    ...(se ? { nec: [{ payer: 'c', isSpouse: false, box1a: se, selfEmploymentIncome: true }], businesses: [{ name: 'b', isSpouse: false, forProfit: true, specialCases: false, materiallyParticipated: true, grossReceipts: se }] } : {}),
    ...(mort ? { mortgages: [{ lender: 'm', box1: mort, box2: 300000 }] } : {}),
    ...(kids ? { dependents: kidAges.map(a => ({ relationship: 'child', age: a, taxId: 'ssn', livedWithYouOverHalfYear: true, filesJointReturn: false, providedOverHalfOwnSupport: false, citizenOrResident: true, otherCanClaimAsQualifyingChild: false, livedInUsOverHalfYear: true })) } : {}),
    deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, spouseItemizes: false, mortgageSpecialSituations: false, hasExcludedForeignIncome: false, giftsOfAppreciatedProperty: false,
      ...(salt ? { stateLocalIncomeOrSalesTax: salt } : {}), ...(prop ? { realEstateTax: prop } : {}), ...(gifts ? { cashGifts: gifts, cashGiftsEligibleForLine12f: gifts } : {}) },
    answers: { hasForeignAccountOrTrust: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false, hasOutOfScopeInterestItems: false, hasOtherIncomeOrAdjustments: false,
      youBornBefore1962: old, spouseBornBefore1962: old, schedule1AValidSsn: true, ssWorksheetExceptions: false, ssLumpSumForEarlierYear: false,
      otherIncomeIncludesEarnedIncome: false, owesScheduleTwoPartOne: false, hasOtherNonrefundableCredits: false, ctcFilerSsn: true,
      eicFilerConditions: true, eicQualifyingChildOfAnother: false, eicChildlessAgeHome: !old && !kids, publicBenefitEligible: true,
      qbiOtherSources: false, qbiHasCarryforward: false, qbiLossCarryforward: 0, qbiReitLossCarryforward: 0,
      ...(st === 'hoh' ? { hohConsideredUnmarried: true, hohHomeAndQualifyingPerson: true } : {}),
      // Tax-Calculator uses the lived-apart Social Security base for every MFS return
      ...(st === 'mfs' ? { mfsLivedWithSpouse: false, ssLivedApartAllYear: true } : {}) } }
  const r = evaluate(input)
  const L = f => r.lines.find(l => l.fact === f)?.value ?? null
  out.push({ id, st, age, w, ws, intr, div, qd, cg, ss, se, salt, prop, mort, gifts, kidAges,
    agi: L('/adjustedGrossIncome'), ti: L('/form1040Line15'), tax: L('/form1040Line16'), amt: L('/form6251Line11'), niit: L('/form8960Line17'),
    ssTaxable: L('/form1040Line6b'), seTax: L('/schedule2Line4'), deduction: L('/form1040Line12e') + (L('/form1040Line12f') ?? 0), qbi: L('/form1040Line13b'), sch1a: L('/form1040Line13a'),
    ctc: L('/form1040Line19'), actc: L('/form1040Line28'), eic: L('/form1040Line27a'),
    q: r.questions.map(q => q.answerKey), stops: r.stops.map(s => s.reason.slice(0, 80)) })
}
console.log(JSON.stringify(out))
