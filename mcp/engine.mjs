// Runs the 1099 fact dictionary on the IRS Fact Graph engine (engine/factgraph.js,
// compiled from github.com/IRS-Public/fact-graph) and explains every result with
// the rule records in build/rules.json.
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import { fileURLToPath } from 'node:url'
import * as fg from '../engine/factgraph.js'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
// Tax year: import './engine.mjs' for 2026, or './engine.mjs?year=2025' for last year's return.
// Each year is its own module instance with its own graph (graph/ty2025/) and rule records (build/rules_2025.json).
export const YEAR = Number(new URL(import.meta.url).searchParams.get('year') || 2026)
if (![2025, 2026].includes(YEAR)) throw new Error(`tax year ${YEAR} is not built; 2025 and 2026 are`)
const Y25 = YEAR === 2025
const GRAPH_DIR = path.join(ROOT, 'graph', Y25 ? 'ty2025' : '')
// 2025 labels: years back one, 2026 amounts to 2025 amounts, 2026 line numbers to 2025's (map written by build_graph.py)
export const YMAP = Y25 ? JSON.parse(fs.readFileSync(path.join(GRAPH_DIR, 'year_map.json'), 'utf8')) : null
const yearText = s => !Y25 ? s : s.replace(new RegExp(`\\b(${Object.keys(YMAP.years).join('|')})\\b`, 'g'), y => YMAP.years[y]).replace(/\$\d{1,3}(?:,\d{3})*(?:\.\d\d)?/g, m => YMAP.amounts[m] || m)
const NUM = '\\d+[a-z]?', SEP = '(?:,? and |, |-| or | through )'
// every number in '4, 7, 10 and 15' moves once, so 18->17 never becomes 16
const seq = (t, m) => t.replace(new RegExp(NUM, 'g'), n => m[n] || n)
const relabel = (s, form) => s.replace(new RegExp(`\\b([Ll]ines? )(${NUM}(?:${SEP}${NUM})*)\\b`, 'g'), (_, w, ls) => w + seq(ls, YMAP.lines[form]))
const relabelRefs = s => s.replace(new RegExp(`\\b(Schedule 1-A|Schedule A|Form 8959|Schedule 2|Form 8995)( \\(Form 1040\\))?(,? lines?) (${NUM}(?:${SEP}${NUM})*)\\b`, 'g'),
  (_, f, x, w, ls) => `${f}${x || ''}${w} ${seq(ls, YMAP.lines[YMAP.formRefs[f]])}`)
const swap13 = s => s.replace(/\b(lines?|Line) 13([ab])\b/g, (_, w, l) => `${w} 13${l === 'a' ? 'b' : 'a'}`)
// same steps as tools/year2025.py to2025()
const label = (fact, s) => !Y25 ? s : swap13(relabelRefs(yearText(s)))

// ---- load dictionary + rules once ----
const moduleXml = fs.readdirSync(GRAPH_DIR).filter(f => f.endsWith('.xml')).sort()
  .map(f => fs.readFileSync(path.join(GRAPH_DIR, f), 'utf8'))
const allFacts = moduleXml.map(x => x.match(/<Facts>([\s\S]*)<\/Facts>/)[1]).join('\n')
const DICTIONARY_XML = `<FactDictionaryModule><Facts>${allFacts}</Facts></FactDictionaryModule>`
const dictionary = fg.FactDictionaryFactory.importFromXml(DICTIONARY_XML)

export const RULES = JSON.parse(fs.readFileSync(path.join(ROOT, 'build', Y25 ? 'rules_2025.json' : 'rules.json'), 'utf8'))
export const RULE_BY_ID = Object.fromEntries(RULES.map(r => [r.id, r]))

// fact path -> { description, rules[], writable }
export const FACT_META = {}
for (const m of allFacts.matchAll(/<Fact path="([^"]+)"><Description>([^<]*)<\/Description><(Writable|Derived)>/g)) {
  const desc = m[2].replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&')
  FACT_META[m[1]] = {
    rules: [...desc.matchAll(/\[([a-zA-Z0-9_.]+)\]/g)].map(x => x[1]),
    description: desc.replace(/\[[a-zA-Z0-9_.]+\]\s*/g, ''),
    writable: m[3] === 'Writable',
  }
}

const STATUS = { single: 'single', mfj: 'marriedFilingJointly', mfs: 'marriedFilingSeparately', hoh: 'headOfHousehold', qss: 'qualifiedSurvivingSpouse' }
const W = t => `gov.irs.factgraph.persisters.${t}Wrapper`
const money = v => ({ $type: W('Dollar'), item: Number(v).toFixed(2) })
const bool = v => ({ $type: W('Boolean'), item: !!v })

// Friendly answer keys -> writable fact paths
const FILER_ANSWERS = {
  hasForeignAccountOrTrust: ['/hasForeignAccountOrTrust', bool],
  hasOtherScheduleDItems: ['/hasOtherScheduleDItems', bool],
  hasCapitalLossCarryover: ['/hasCapitalLossCarryover', bool],
  anyEmployerStockSales: ['/writableAnyEmployerStockSales', bool],
  hasUnreportedWashSale: ['/writableHasUnreportedWashSale', bool],
  prior2025Line15: ['/writablePrior2025Line15', money],
  prior2025SchedDLine21: ['/writablePrior2025SchedDLine21', money],
  prior2025SchedDLine7: ['/writablePrior2025SchedDLine7', money],
  prior2025SchedDLine15: ['/writablePrior2025SchedDLine15', money],
  // the same four, named by role so they read right in either year (for 2025 they are the 2024 return's numbers)
  priorYearLine15: ['/writablePrior2025Line15', money],
  priorYearSchedDLine21: ['/writablePrior2025SchedDLine21', money],
  priorYearSchedDLine7: ['/writablePrior2025SchedDLine7', money],
  priorYearSchedDLine15: ['/writablePrior2025SchedDLine15', money],
  hasOutOfScopeInterestItems: ['/hasOutOfScopeInterestItems', bool],
  claimsSavingsBondEducationExclusion: ['/writableClaimsSavingsBondEducationExclusion', bool],
  foreignTaxOtherConditionsConfirmed: ['/foreignTaxWritableOtherConditionsConfirmed', bool],
  taxableIncome: ['/taxableIncome', money],
  hasOtherIncomeOrAdjustments: ['/writableHasOtherIncomeOrAdjustments', bool],
  deferralsOverLimitAreCatchUp: ['/writableDeferralsOverLimitAreCatchUp', bool],
  iraBasisOrConversion: ['/writableIraBasisOrConversion', bool],
  ssLivedApartAllYear: ['/writableSsLivedApartAllYear', bool],
  ssWorksheetExceptions: ['/writableSsWorksheetExceptions', bool],
  ssLumpSumForEarlierYear: ['/writableSsLumpSumForEarlierYear', bool],
  form1040Line8: ['/form1040WritableLine8', money],
  ssOtherAdjustments: ['/writableSsOtherAdjustments', money],
  youBornBefore1962: ['/writableYouBornBefore1962', bool],
  spouseBornBefore1962: ['/writableSpouseBornBefore1962', bool],
  // 2025's cutoff is a year earlier (born before January 2, 1961); same facts
  youBornBefore1961: ['/writableYouBornBefore1962', bool],
  spouseBornBefore1961: ['/writableSpouseBornBefore1962', bool],
  schedule1AValidSsn: ['/writableSchedule1AValidSsn', bool],
  tipsQualify: ['/writableTipsQualify', bool],
  schedule1AOtherItems: ['/writableSchedule1AOtherItems', bool],
  iraSpecialCases: ['/writableIraSpecialCases', bool],
  // filing status checks (asked only for head of household or qualifying surviving spouse)
  hohConsideredUnmarried: ['/writableHohConsideredUnmarried', bool],
  hohHomeAndQualifyingPerson: ['/writableHohHomeAndQualifyingPerson', bool],
  qssSpouseDiedInTime: ['/writableQssSpouseDiedInTime', bool],
  qssOtherConditions: ['/writableQssOtherConditions', bool],
  // layer 11: family credits (asked only when they matter)
  otherIncomeIncludesEarnedIncome: ['/writableOtherIncomeIncludesEarnedIncome', bool],
  owesScheduleTwoPartOne: ['/writableOwesScheduleTwoPartOne', bool],
  hasOtherNonrefundableCredits: ['/writableHasOtherNonrefundableCredits', bool],
  ctcFilerSsn: ['/writableCtcFilerSsn', bool],
  eicFilerConditions: ['/writableEicFilerConditions', bool],
  eicQualifyingChildOfAnother: ['/writableEicQualifyingChildOfAnother', bool],
  eicChildlessAgeHome: ['/writableEicChildlessAgeHome', bool],
  publicBenefitEligible: ['/writablePublicBenefitEligible', bool],
  careProviderQualifies: ['/writableCareProviderQualifies', bool],
  spouseStudentOrDisabled: ['/writableSpouseStudentOrDisabled', bool],
  priorYearCareExpenses: ['/writablePriorYearCareExpenses', bool],
  dependentCareBenefitSpecialCases: ['/writableDependentCareBenefitSpecialCases', bool],
  // layer 13: QBI deduction (Form 8995)
  qbiOtherSources: ['/writableQbiOtherSources', bool],
  qbiHasCarryforward: ['/writableQbiHasCarryforward', bool],
  qbiLossCarryforward: ['/writableQbiLossCarryforward', money],
  qbiReitLossCarryforward: ['/writableQbiReitLossCarryforward', money],
  // layer 14: net investment income tax (Form 8960) and AMT (Form 6251)
  niitOtherItems: ['/writableNiitOtherItems', bool],
  amtOtherItems: ['/writableAmtOtherItems', bool],
  // layer 15: education credits (Form 8863) and student loan interest
  educationSpecialCases: ['/writableEducationSpecialCases', bool],
  educationFilerIdOk: ['/writableEducationFilerIdOk', bool],
  aotcRefundNotAllowed: ['/writableAotcRefundNotAllowed', bool],
  studentLoanQualifies: ['/writableStudentLoanQualifies', bool],
  // layer 18: Form 5329; layer 19: Schedule E and Form 8582
  form5329OtherParts: ['/writableForm5329OtherParts', bool],
  mfsLivedWithSpouse: ['/writableMfsLivedWithSpouse', bool],
  rentalSpecialCases: ['/writableRentalSpecialCases', bool],
  rentalModifiedAgi: ['/form8582WritableMagiTyped', money],
}
export const LAYER17_19_ANSWERS = ['form5329OtherParts', 'mfsLivedWithSpouse', 'rentalSpecialCases']
export const NIIT_AMT_ANSWERS = ['niitOtherItems', 'amtOtherItems']
export const EDUCATION_ANSWERS = ['educationSpecialCases', 'educationFilerIdOk', 'aotcRefundNotAllowed', 'studentLoanQualifies']
export const QBI_ANSWERS = ['qbiOtherSources', 'qbiHasCarryforward', 'qbiLossCarryforward', 'qbiReitLossCarryforward']
export const FAMILY_ANSWERS = ['otherIncomeIncludesEarnedIncome', 'owesScheduleTwoPartOne', 'hasOtherNonrefundableCredits', 'ctcFilerSsn', 'eicFilerConditions',
  'eicQualifyingChildOfAnother', 'eicChildlessAgeHome', 'publicBenefitEligible', 'careProviderQualifies', 'spouseStudentOrDisabled', 'priorYearCareExpenses',
  'dependentCareBenefitSpecialCases']
// Deduction inputs (Schedule A, standard deduction). Passed as input.deductions.
const DED_ANSWERS = {
  adjustedGrossIncome: ['/writableAdjustedGrossIncome', money],
  canBeClaimedAsDependent: ['/writableCanBeClaimedAsDependent', bool],
  spouseItemizes: ['/writableSpouseItemizes', bool],
  agedBlindBoxes: ['/writableAgedBlindBoxes', v => { if (![0, 1, 2, 3, 4].includes(v)) throw new Error('agedBlindBoxes must be 0 to 4'); return { $type: W('Int'), item: v } }],
  medicalExpenses: ['/writableMedicalExpenses', money],
  stateLocalIncomeOrSalesTax: ['/writableStateLocalIncomeOrSalesTax', money],
  realEstateTax: ['/writableRealEstateTax', money],
  personalPropertyTax: ['/writablePersonalPropertyTax', money],
  mortgageInterestNotOn1098: ['/writableMortgageInterestNotOn1098', money],
  pointsNotOn1098: ['/writablePointsNotOn1098', money],
  investmentInterest: ['/writableInvestmentInterest', money],
  cashGifts: ['/writableCashGifts', money],
  noncashGifts: ['/writableNoncashGifts', money],
  charityCarryover: ['/writableCharityCarryover', money],
  mortgageSpecialSituations: ['/writableMortgageSpecialSituations', bool],
  hasExcludedForeignIncome: ['/writableHasExcludedForeignIncome', bool],
  giftsOfAppreciatedProperty: ['/writableGiftsOfAppreciatedProperty', bool],
  hasOtherItemizedDeductions: ['/writableHasOtherItemizedDeductions', bool],
  // typed QBI deduction: used only where Form 8995 isn't figured (above its threshold, K-1s and the like)
  form1040Line13b: [['/writableQbiTyped', '/writableQbiTypedTopBracket'], money],
  qbiDeduction: [['/writableQbiTyped', '/writableQbiTypedTopBracket'], money],   // same: the QBI line is 13b in 2026 and 13a in 2025
  cashGiftsEligibleForLine12f: ['/writableCashGiftsEligibleForLine12f', money],
  // student loan interest (Schedule 1 line 21): interest actually paid (1098-E box 1 is the starting point) and the part paid with tax-free 529 earnings
  studentLoanInterestPaid: ['/writableStudentLoanInterestPaid', money],
  studentLoanPaidFrom529Earnings: ['/writableStudentLoanPaidFrom529Earnings', money],
}
const ITEM_ANSWERS = {
  holdingPeriodMet: ['writableHoldingPeriodMet', bool],
  nonQualifyingPortionOf1b: ['writableNonQualifyingPortionOf1b', money],
  box3ExceedsBasis: ['writableBox3ExceedsBasis', bool],
  box5HeldOver45Days: ['writableBox5HeldOver45Days', bool],
}
// Sale fields -> writable fact names inside /sales/#id/
const SALE_FORMS = ['1099b', '1099da', 'noneSecurity', 'noneDigital']
const SALE_FIELDS = {
  description: ['description', v => ({ $type: W('String'), item: String(v) })],
  form: ['form', v => { if (!SALE_FORMS.includes(v)) throw new Error(`sale form must be one of ${SALE_FORMS.join(', ')}`); return { $type: W('Enum'), item: { enumOptionsPath: '/saleFormOptions', value: v } } }],
  term: ['term', v => { if (!['short', 'long'].includes(v)) throw new Error('sale term must be short or long'); return { $type: W('Enum'), item: { enumOptionsPath: '/saleTermOptions', value: v } } }],
  proceeds: ['writableProceeds', money],
  basis: ['writableReportedBasis', money],
  basisReportedToIrs: ['writableBasisReportedToIrs', bool],
  washSale: ['writableWashSale', money],
  washSaleFound: ['writableWashSaleFound', money],
  washBasisAdded: ['writableWashBasisAdded', money],
  marketDiscount: ['writableMarketDiscount', money],
  withholding: ['writableWithholding', money],
  ordinaryBox: ['writableOrdinaryBox', bool],
  collectiblesOrQofBox: ['writableCollectiblesOrQofBox', bool],
  lossNotAllowedBox: ['writableLossNotAllowedBox', bool],
  isEmployerStock: ['writableIsEmployerStock', bool],
  correctBasis: ['writableCorrectBasis', money],
  ownBasis: ['writableOwnBasis', money],
}
export const SALE_FIELD_NAMES = Object.keys(SALE_FIELDS)
export const DEDUCTION_FIELDS = Object.keys(DED_ANSWERS)
// Layer 10 inputs: input.gambling.{winnings, losses}, input.form6781.netGain
export const OTHER_FIELDS = {
  gambling: { winnings: '/writableGamblingWinnings', losses: '/writableGamblingLosses' },
  form6781: { netGain: '/writableSection1256NetGain' },
}
// W-2 fields -> writable fact names inside /w2s/#id/
export const W2_BOXES = ['1', '2', '3', '4', '5', '6', '7', '8', '10', '11']
export const W2_CODES = ['A', 'B', 'M', 'N', 'D', 'E', 'F', 'S', 'AA', 'BB', 'H', 'K', 'R', 'Z', 'T', 'II', 'TA', 'V', 'W', 'TP', 'TT']
// Box 12 codes that change nothing on the return (information only); accepted and ignored.
export const W2_INFO_CODES = ['C', 'G', 'J', 'L', 'P', 'Q', 'Y', 'DD', 'EE', 'FF', 'GG', 'HH']
const W2_FIELDS = {
  employer: ['employer', v => ({ $type: W('String'), item: String(v) })],
  isSpouse: ['writableIsSpouse', bool],
  stateLocalTax: ['writableStateLocalTax', money],
  statutoryEmployee: ['writableStatutoryEmployee', bool],
  nonqualifiedPensionInBox1: ['writableNonqualifiedPensionInBox1', bool],
  ...Object.fromEntries(W2_BOXES.map(b => [`box${b}`, [`writableBox${b}`, money]])),
  // 2025 W-2s had no codes TP and TT: tips default to box 7 (qualifiedTips overrides), overtime is typed from records
  ...(Y25 ? { qualifiedOvertime: ['writableQualifiedOvertime', money], qualifiedTips: ['writableQualifiedTips', money] } : {}),
}
export const W2_FIELD_NAMES = [...Object.keys(W2_FIELDS), 'box12']
// 1099-R fields -> writable fact names inside /form1099Rs/#id/
export const R_CODES = ['1', '2', '3', '4', '7', 'B', 'G', 'H', 'J', 'Q', 'S', 'T', 'Y']
export const R_OTHER_CODES = ['5', '6', '8', '9', 'A', 'C', 'D', 'E', 'F', 'K', 'L', 'M', 'N', 'P', 'R', 'U', 'W']
const R_FIELDS = {
  payer: ['payer', v => ({ $type: W('String'), item: String(v) })],
  stateLocalTax: ['writableStateLocalTax', money],
  box1: ['writableBox1', money], box2a: ['writableBox2a', money], box3: ['writableBox3', money], box4: ['writableBox4', money], box5: ['writableBox5', money],
  box2bNotDetermined: ['writableBox2bNotDetermined', bool], ira: ['writableBox7bIra', bool], trumpAccount: ['writableBox7cTrump', bool],
  rolledOver: ['writableRolledOver', money], qcd: ['writableQcd', money], rothFiveYearsMet: ['writableRothFiveYearsMet', bool],
  earlyExceptionClaimed: ['writableEarlyExceptionClaimed', bool],
  // layer 18 (Form 5329 Part I): the exception amount and number, and whose payout it is on a joint return
  earlyExceptionAmount: ['writableEarlyExceptionAmount', money],
  earlyExceptionNumber: ['writableEarlyExceptionNumber', v => { const n = Number(v); if (!Number.isInteger(n) || n < 1 || (n > 24 && n !== 99)) throw new Error('earlyExceptionNumber must be a Form 5329 exception number, 1 to 24 or 99'); return { $type: W('Int'), item: n } }],
  isSpouse5329: ['writableIsSpouse5329', bool],
  convertedToRoth: ['writableConvertedToRoth', money], isSpouse8606: ['writableIsSpouse8606', bool],
}
export const R_FIELD_NAMES = [...Object.keys(R_FIELDS), 'codes']
// SSA-1099 / RRB-1099 fields -> writable fact names inside /ssaReports/#id/ (box6 on SSA-1099 and box10 on RRB-1099 are both withholding)
export const SS_FORMS = ['ssa', 'rrb']
const SS_FIELDS = { box3: 'writableBox3', box4: 'writableBox4', box5: 'writableBox5', withholding: 'writableWithholding', box6: 'writableWithholding', box10: 'writableWithholding' }
export const SS_FIELD_NAMES = ['form', ...Object.keys(SS_FIELDS)]
// New-vehicle loans (Schedule 1-A Part IV) -> writable fact names inside /vehicleLoans/#id/
const VL_FIELDS = { lender: ['lender', v => ({ $type: W('String'), item: String(v) })], interest: ['writableInterest', money], deductedElsewhere: ['writableDeductedElsewhere', money],
  newVehicle: ['writableNewVehicle', bool], assembledInUs: ['writableAssembledInUs', bool], loanQualifies: ['writableLoanQualifies', bool] }
export const VL_FIELD_NAMES = Object.keys(VL_FIELDS)
// 1099-NEC fields -> writable fact names inside /form1099Necs/#id/
const NEC_FIELDS = { payer: ['payer', v => ({ $type: W('String'), item: String(v) })], isSpouse: ['writableIsSpouse', bool], selfEmploymentIncome: ['writableSelfEmploymentIncome', bool],
  box1a: ['writableBox1a', money], box1b: ['writableBox1b', money], box1d: ['writableBox1d', money], box3: ['writableBox3', money], box4: ['writableBox4', money] }
export const NEC_FIELD_NAMES = Object.keys(NEC_FIELDS)
// Schedule C fields -> writable fact names inside /businesses/#id/
export const SC_EXPENSES = { advertising: '8', commissions: '10', contractLabor: '11', depletion: '12', depreciation: '13', employeeBenefits: '14', insurance: '15',
  mortgageInterest: '16a', vehicleLoanInterest: '16b', otherInterest: '16c', legal: '17', office: '18', pensionPlans: '19', rentVehicles: '20a', rentOther: '20b',
  repairs: '21', supplies: '22', taxesLicenses: '23', travel: '24a', utilities: '25', wages: '26', energyEfficientBuildings: '27a', otherExpenses: '27b' }
const SC_FIELDS = { name: ['name', v => ({ $type: W('String'), item: String(v) })], isSpouse: ['writableIsSpouse', bool], forProfit: ['writableForProfit', bool],
  specialCases: ['writableSpecialCases', bool], materiallyParticipated: ['writableMateriallyParticipated', bool], allAtRisk: ['writableAllAtRisk', bool],
  qbiOtherAdjustments: ['writableQbiOtherAdjustments', money],
  grossReceipts: ['writableLine1', money], returns: ['writableLine2', money], costOfGoodsSold: ['writableLine4', money], otherIncome: ['writableLine6', money],
  carActual: ['writableCarActual', money], milesJanJun: ['writableMilesJanJun', money], milesJulDec: ['writableMilesJulDec', money], parkingTolls: ['writableParkingTolls', money],
  mealsPaid: ['writableMealsPaid', money], homeOfficeSqFt: ['writableHomeOfficeSqFt', money],
  ...Object.fromEntries(Object.entries(SC_EXPENSES).map(([k, l]) => [k, [`writableLine${l}`, money]])) }
export const SC_FIELD_NAMES = Object.keys(SC_FIELDS)
// Form 8606 Part I numbers the 1099-R does not show, per person: input.form8606 = { you: {...}, spouse: {...} }
// Dependents (layer 11) -> writable fact names inside /dependents/#id/
export const DEP_RELATIONSHIPS = { child: 'Child', grandchild: 'Grandchild', sibling: 'Sibling', niece_nephew: 'SiblingDescendant', parent: 'Parent',
  other_relative: 'OtherRelative', household_member: 'HouseholdMember' }
export const DEP_TAX_IDS = { ssn: [true, true], ssn_not_valid_for_work: [false, true], itin: [false, true], atin: [false, true], none: [false, false] }
const DEP_BOOLS = ['livedWithYouOverHalfYear', 'youngerThanYou', 'student', 'disabled', 'providedOverHalfOwnSupport', 'filesJointReturn', 'citizenOrResident',
  'otherCanClaimAsQualifyingChild', 'livedWithYouAllYear', 'qualifyingChildOfAnother', 'youProvidedOverHalfSupport', 'livedInUsOverHalfYear']
const cap = k => k[0].toUpperCase() + k.slice(1)
const DEP_FIELDS = { name: ['name', v => ({ $type: W('String'), item: String(v) })],
  age: ['age', v => { const n = Number(v); if (!Number.isInteger(n) || n < 0 || n > 125) throw new Error('dependent age must be a whole number of years (age at the end of the year)'); return { $type: W('Int'), item: n } }],
  grossIncome: ['writableGrossIncome', money], careExpenses: ['writableCareExpenses', money],
  ...Object.fromEntries(DEP_BOOLS.map(k => [k, [`writable${cap(k)}`, bool]])) }
export const DEP_FIELD_NAMES = ['relationship', 'taxId', ...Object.keys(DEP_FIELDS)]
// Layer 12: 1099-MISC, 1099-K, 1099-SA and HSAs (Form 8889) -> writable facts inside each collection item
const str = v => ({ $type: W('String'), item: String(v) })
const int = name => v => { const n = Number(v); if (!Number.isInteger(n) || n < 0 || n > 12) throw new Error(`${name} must be a whole number of months, 0 to 12`); return { $type: W('Int'), item: n } }
const boxMap = boxes => Object.fromEntries(boxes.map(b => [b, [`writable${cap(b)}`, money]]))
const MISC_FIELDS = { payer: ['payer', str], isSpouse: ['writableIsSpouse', bool], box3Business: ['writableBox3Business', bool], box3PrizeOrAward: ['writableBox3PrizeOrAward', bool],
  ...boxMap(['box1', 'box2', 'box3', 'box4', 'box5', 'box6', 'box8', 'box9', 'box10', 'box11', 'box12', 'box15', ...(Y25 ? [] : ['box13a', 'box14'])]) }
export const MISC_FIELD_NAMES = Object.keys(MISC_FIELDS)
const K_FIELDS = { filer: ['filer', str], isSpouse: ['writableIsSpouse', bool], allBusiness: ['writableAllBusiness', bool], gainSalesEntered: ['writableGainSalesEntered', bool],
  ...boxMap(['box1a', 'box4', ...(Y25 ? [] : ['box1c']), 'errorPart', 'personalLossPart', 'personalGainPart', 'otherPart']) }
export const K_FIELD_NAMES = Object.keys(K_FIELDS)
const SA_ACCOUNTS = ['hsa', 'archer', 'ma']
const SA_FIELDS = { payer: ['payer', str], isSpouse: ['writableIsSpouse', bool], ...boxMap(['box1', 'box2']) }
export const SA_FIELD_NAMES = [...Object.keys(SA_FIELDS), 'code', 'account']
const HSA_BOOLS = ['isSpouse', 'eligibleOnDecember1', 'familyOnDecember1', 'useLastMonthRule', 'age55OrOlder', 'spouseHasSeparateHsa', 'employerTimingIssue', 'excessWithdrawn', 'testingPeriodFailure']
const HSA_FIELDS = { ...Object.fromEntries(HSA_BOOLS.map(k => [k, [`writable${cap(k)}`, bool]])),
  monthsSelfOnly: ['writableMonthsSelfOnly', int('hsa monthsSelfOnly')], monthsFamily: ['writableMonthsFamily', int('hsa monthsFamily')],
  ...boxMap(['contributions', 'rolledOver', 'fundingDistribution', 'archerMsaContributions', 'familyLimitShare', 'qualifiedMedicalExpenses', 'exceptedAmount']) }
export const HSA_FIELD_NAMES = Object.keys(HSA_FIELDS)
export const HSA_QUESTIONS = ['isSpouse', 'monthsSelfOnly', 'monthsFamily', 'eligibleOnDecember1', 'familyOnDecember1', 'useLastMonthRule', 'age55OrOlder', 'spouseHasSeparateHsa',
  'employerTimingIssue', 'excessWithdrawn', 'testingPeriodFailure', 'qualifiedMedicalExpenses', 'exceptedAmount']
// Layer 14: incentive stock option exercises (Form 3921), one item per exercise
const shareCount = v => { const n = Number(v); if (!Number.isInteger(n) || n <= 0) throw new Error('iso shares must be a whole number of shares (Form 3921 box 5)'); return { $type: W('Int'), item: n } }
const ISO_FIELDS = { shares: ['shares', shareCount], exercisePrice: ['writableExercisePrice', money], fmvAtExercise: ['writableFmvAtExercise', money],
  soldSameYear: ['writableSoldSameYear', bool], vestedAtExercise: ['writableVestedAtExercise', bool] }
export const ISO_FIELD_NAMES = Object.keys(ISO_FIELDS)
export const ISO_QUESTIONS = ['soldSameYear', 'vestedAtExercise']
// Layer 15: students for the education credits (Form 8863 Part III), one item per student
const STUDENT_MONEY = ['tuitionPaid', 'courseMaterials', 'taxFreeAssistance', 'refunds', 'paidWith529']
export const STUDENT_QUESTIONS = ['isDependent', 'received1098T', 'idOk', 'aotcClaimed4Years', 'halfTimeDegree', 'firstFourYearsDone', 'felonyDrug']
const STUDENT_FIELDS = { name: ['name', v => ({ $type: W('String'), item: String(v) })], ...boxMap(STUDENT_MONEY),
  ...Object.fromEntries(STUDENT_QUESTIONS.map(k => [k, [`writable${cap(k)}`, bool]])) }
export const STUDENT_FIELD_NAMES = Object.keys(STUDENT_FIELDS)
// Layer 17: Form 8801 (input.amtCredit): last year's numbers. priorFilingStatus defaults to this year's.
const AMT_CREDIT_MONEY = ['prior6251Line1', 'prior6251Line2a', 'prior6251Line2b', 'prior6251Line2c', 'prior6251Line2d', 'prior6251Line2e', 'prior6251Line2g', 'prior6251Line2h',
  'prior6251Line10', 'prior6251Line11', 'priorForeignTaxCredit', 'priorCarryforward', 'priorQdcgtLine4', 'priorQdcgtLine5', 'priorScheduleDLine19']
export const AMT_CREDIT_FIELD_NAMES = ['priorFilingStatus', ...AMT_CREDIT_MONEY, 'specialCases']
// Layer 18: Form 5329 per person (input.form5329.you / .spouse)
const F5329_MONEY = ['traditionalContributions', 'rothContributions', 'traditionalExcessWithdrawn', 'rothExcessWithdrawn', 'priorTraditionalExcess', 'traditionalDistributions',
  'priorExcessReturned', 'priorRothExcess', 'priorHsaExcess', 'rmdRequired', 'rmdTaken', 'rothDistributionsTyped']
export const F5329_QUESTIONS = ['age50', 'taxableCompensation', 'traditionalValue', 'rothValue', 'hsaValue', 'rmdCorrected', 'rmdWaiver']
const F5329_Q_MONEY = ['taxableCompensation', 'traditionalValue', 'rothValue', 'hsaValue']
export const F5329_FIELD_NAMES = [...F5329_MONEY, ...F5329_QUESTIONS]
// Layer 19: rentals (Schedule E Part I), one item per property or royalty source
export const RENTAL_TYPES = { single_family: 1, multi_family: 2, vacation_short_term: 3, commercial: 4, land: 5, royalties: 6, self_rental: 7, other: 8 }
const RENTAL_EXPENSES = ['advertising', 'autoTravel', 'cleaningMaintenance', 'commissions', 'insurance', 'legalProfessional', 'managementFees', 'mortgageInterest',
  'vehicleLoanInterest', 'otherInterest', 'repairs', 'supplies', 'taxes', 'utilities', 'depreciation', 'otherExpenses']
export const RENTAL_QUESTIONS = ['expensesAreRentalShare', 'averageStayShort', 'activelyParticipated', 'allAtRisk']
const days = name => v => { const n = Number(v); if (!Number.isInteger(n) || n < 0 || n > 366) throw new Error(`${name} must be a whole number of days, 0 to 366`); return { $type: W('Int'), item: n } }
const RENTAL_FIELDS = { name: ['name', v => ({ $type: W('String'), item: String(v) })],
  propertyType: ['propertyType', v => { const n = RENTAL_TYPES[v] ?? Number(v); if (!Number.isInteger(n) || n < 1 || n > 8) throw new Error(`rentals propertyType must be one of ${Object.keys(RENTAL_TYPES).join(', ')} (or 1-8, Schedule E line 1b)`); return { $type: W('Int'), item: n } }],
  fairRentalDays: ['writableFairRentalDays', days('rentals fairRentalDays')], personalUseDays: ['writablePersonalUseDays', days('rentals personalUseDays')],
  ...boxMap(['rents', 'royalties', ...RENTAL_EXPENSES, 'priorUnallowedLoss']), ...Object.fromEntries(RENTAL_QUESTIONS.map(k => [k, [`writable${cap(k)}`, bool]])) }
export const RENTAL_FIELD_NAMES = Object.keys(RENTAL_FIELDS)
const F8606_FIELDS = { nondeductibleContributions: 'Line1', priorBasis: 'Line2', contributionsMadeNextYear: 'Line4', yearEndValue: 'Line6',
  // Part III (Roth IRA payouts): basis carried by the IRA basis record (mcp/ira_ledger.mjs)
  rothContributionBasis: 'Line22', rothConversionBasisPrior: 'Line24Prior' }
// Part III extras: plan rollovers into a Roth IRA this year (optional numbers), and the recapture questions
const F8606_EXTRA = ['planRothTaxable', 'planRothNontaxable', 'hadRecentConversions', 'recentConversions']
export const F8606_FIELD_NAMES = [...Object.keys(F8606_FIELDS), ...F8606_EXTRA]
export const MORTGAGE_BOXES = ['1', '2', '4', '5', '6']
export const INT_BOXES = ['1', '2', '3', '4', '6', '8', '9', '10', '11', '12', '13']
export const DIV_BOXES = ['1a', '1b', '2a', '2b', '2c', '2d', '2e', '2f', '3', '4', '5', '6', '7', '12', '13']

export function stableId(prefix, i) {
  const h = crypto.createHash('sha1').update(prefix + i).digest('hex')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-8${h.slice(17, 20)}-${h.slice(20, 32)}`
}

/** Build a persisted Fact Graph (Direct File scenario format) from friendly input. */
export function toFactGraphJson(input) {
  const facts = {}
  if (input.filingStatus) {
    if (!STATUS[input.filingStatus]) throw new Error(`filingStatus must be one of ${Object.keys(STATUS).join(', ')}`)
    facts['/filingStatus'] = { $type: W('Enum'), item: { enumOptionsPath: '/filingStatusOptions', value: STATUS[input.filingStatus] } }
  }
  const coll = (key, root, boxes) => {
    const items = input[key] || []
    const ids = items.map((_, i) => stableId(key, i))
    facts[root] = { $type: W('Collection'), item: { items: ids } }
    items.forEach((it, i) => {
      const base = `${root}/#${ids[i]}`
      if (it.payer) facts[`${base}/payer`] = { $type: W('String'), item: String(it.payer) }
      for (const b of boxes) {
        const v = it[`box${b}`]
        if (v !== undefined && v !== null && v !== '') facts[`${base}/writableBox${b}`] = money(v)
      }
      for (const [k, [p, f]] of Object.entries(ITEM_ANSWERS)) if (it[k] !== undefined) facts[`${base}/${p}`] = f(it[k])
      const unknown = Object.keys(it).filter(k => k !== 'payer' && !ITEM_ANSWERS[k] && !boxes.map(b => `box${b}`).includes(k))
      if (unknown.length) throw new Error(`${key}[${i}] has fields this graph does not know: ${unknown.join(', ')}`)
    })
    return ids
  }
  const sales = input.sales || []
  const saleIds = sales.map((_, i) => stableId('sales', i))
  facts['/sales'] = { $type: W('Collection'), item: { items: saleIds } }
  sales.forEach((it, i) => {
    for (const [k, v] of Object.entries(it)) {
      if (!SALE_FIELDS[k]) throw new Error(`sales[${i}] has a field this graph does not know: ${k}. Known: ${SALE_FIELD_NAMES.join(', ')}`)
      if (v === undefined || v === null || v === '') continue   // blank box: leave unwritten
      const [p, f] = SALE_FIELDS[k]; facts[`/sales/#${saleIds[i]}/${p}`] = f(v)
    }
  })
  const w2s = input.w2s || []
  const w2Ids = w2s.map((_, i) => stableId('w2s', i))
  facts['/w2s'] = { $type: W('Collection'), item: { items: w2Ids } }
  w2s.forEach((w, i) => {
    for (const [k, v] of Object.entries(w)) {
      if (v === undefined || v === null || v === '') continue
      if (k === 'box12') {
        // accepts {D: 5000, W: 1200} or [{code: 'D', amount: 5000}, ...]
        const pairs = Array.isArray(v) ? v.map(x => [x.code, x.amount]) : Object.entries(v)
        const seen = {}
        for (const [c0, amt] of pairs) {
          const c = String(c0).toUpperCase().trim()
          if (W2_INFO_CODES.includes(c)) continue
          if (Y25 && ['TP', 'TT', 'TA'].includes(c)) throw new Error(`w2s[${i}] box 12 code ${c} doesn't exist on 2025 W-2s. For 2025 use box7 (or qualifiedTips) for tips and qualifiedOvertime for overtime; Trump accounts start in 2026`)
          if (!W2_CODES.includes(c)) throw new Error(`w2s[${i}] box 12 code "${c0}" is not a ${YEAR} code. Known: ${[...W2_CODES, ...W2_INFO_CODES].join(', ')}`)
          seen[c] = (seen[c] || 0) + Number(amt)
        }
        for (const [c, amt] of Object.entries(seen)) facts[`/w2s/#${w2Ids[i]}/writableBox12${c}`] = money(amt)
        continue
      }
      if (!Y25 && ['qualifiedTips', 'qualifiedOvertime'].includes(k)) throw new Error(`w2s[${i}].${k} is for 2025 returns (pass taxYear 2025). 2026 W-2s report tips and overtime in box 12 codes TP and TT`)
      if (!W2_FIELDS[k]) throw new Error(`w2s[${i}] has a field this graph does not know: ${k}. Known: ${W2_FIELD_NAMES.join(', ')}`)
      const [p, f] = W2_FIELDS[k]; facts[`/w2s/#${w2Ids[i]}/${p}`] = f(v)
    }
  })
  const rs = input.retirement || []
  const rIds = rs.map((_, i) => stableId('retirement', i))
  facts['/form1099Rs'] = { $type: W('Collection'), item: { items: rIds } }
  rs.forEach((r, i) => {
    for (const [k, v] of Object.entries(r)) {
      if (v === undefined || v === null || v === '') continue
      if (k === 'codes') {
        // box 7a: "7", "1B", "4G", or ["1", "B"]
        const list = Array.isArray(v) ? v.map(x => String(x).toUpperCase().trim()) : String(v).toUpperCase().replace(/[^0-9A-Z]/g, '').split('')
        for (const c of list) {
          if (R_CODES.includes(c)) facts[`/form1099Rs/#${rIds[i]}/writableCode${c}`] = bool(true)
          else if (R_OTHER_CODES.includes(c)) facts[`/form1099Rs/#${rIds[i]}/writableCodeOther`] = bool(true)
          else throw new Error(`retirement[${i}] box 7a code "${c}" is not a ${YEAR} code. Known: ${[...R_CODES, ...R_OTHER_CODES].join(', ')}`)
        }
        continue
      }
      if (!R_FIELDS[k]) throw new Error(`retirement[${i}] has a field this graph does not know: ${k}. Known: ${R_FIELD_NAMES.join(', ')}`)
      const [p, f] = R_FIELDS[k]; facts[`/form1099Rs/#${rIds[i]}/${p}`] = f(v)
    }
    if (!r.codes) throw new Error(`retirement[${i}] needs codes (box 7a distribution code, e.g. "7")`)
  })
  const sss = input.socialSecurity || []
  const ssIds = sss.map((_, i) => stableId('socialSecurity', i))
  facts['/ssaReports'] = { $type: W('Collection'), item: { items: ssIds } }
  sss.forEach((r, i) => {
    if (r.form !== undefined && !SS_FORMS.includes(r.form)) throw new Error(`socialSecurity[${i}] form must be ssa (SSA-1099) or rrb (RRB-1099)`)
    if (r.form === 'ssa' && r.box10 !== undefined) throw new Error(`socialSecurity[${i}]: an SSA-1099 has no box 10; withholding is box 6`)
    if (r.form === 'rrb' && r.box6 !== undefined) throw new Error(`socialSecurity[${i}]: on an RRB-1099 withholding is box 10, not box 6`)
    for (const [k, v] of Object.entries(r)) {
      if (k === 'form' || v === undefined || v === null || v === '') continue
      if (!SS_FIELDS[k]) throw new Error(`socialSecurity[${i}] has a field this graph does not know: ${k}. Known: ${SS_FIELD_NAMES.join(', ')}`)
      facts[`/ssaReports/#${ssIds[i]}/${SS_FIELDS[k]}`] = money(v)
    }
  })
  const vls = input.vehicleLoans || []
  const vlIds = vls.map((_, i) => stableId('vehicleLoans', i))
  facts['/vehicleLoans'] = { $type: W('Collection'), item: { items: vlIds } }
  vls.forEach((r, i) => {
    for (const [k, v] of Object.entries(r)) {
      if (v === undefined || v === null || v === '') continue
      if (!VL_FIELDS[k]) throw new Error(`vehicleLoans[${i}] has a field this graph does not know: ${k}. Known: ${VL_FIELD_NAMES.join(', ')}`)
      const [p, f] = VL_FIELDS[k]; facts[`/vehicleLoans/#${vlIds[i]}/${p}`] = f(v)
    }
  })
  const necs = input.nec || []
  const necIds = necs.map((_, i) => stableId('nec', i))
  facts['/form1099Necs'] = { $type: W('Collection'), item: { items: necIds } }
  necs.forEach((r, i) => {
    for (const [k, v] of Object.entries(r)) {
      if (v === undefined || v === null || v === '') continue
      if (!NEC_FIELDS[k]) throw new Error(`nec[${i}] has a field this graph does not know: ${k}. Known: ${NEC_FIELD_NAMES.join(', ')}`)
      const [p, f] = NEC_FIELDS[k]; facts[`/form1099Necs/#${necIds[i]}/${p}`] = f(v)
    }
  })
  const bizs = input.businesses || []
  const bizIds = bizs.map((_, i) => stableId('businesses', i))
  facts['/businesses'] = { $type: W('Collection'), item: { items: bizIds } }
  bizs.forEach((r, i) => {
    for (const [k, v] of Object.entries(r)) {
      if (v === undefined || v === null || v === '') continue
      if (!SC_FIELDS[k]) throw new Error(`businesses[${i}] has a field this graph does not know: ${k}. Known: ${SC_FIELD_NAMES.join(', ')}`)
      const [p, f] = SC_FIELDS[k]; facts[`/businesses/#${bizIds[i]}/${p}`] = f(v)
    }
  })
  const deps = input.dependents || []
  const depIds = deps.map((_, i) => stableId('dependents', i))
  facts['/dependents'] = { $type: W('Collection'), item: { items: depIds } }
  deps.forEach((d, i) => {
    const base = `/dependents/#${depIds[i]}`
    for (const [k, v] of Object.entries(d)) {
      if (v === undefined || v === null || v === '') continue
      if (k === 'relationship') {
        const r = DEP_RELATIONSHIPS[v]
        if (!r) throw new Error(`dependents[${i}].relationship must be one of ${Object.keys(DEP_RELATIONSHIPS).join(', ')}`)
        for (const x of Object.values(DEP_RELATIONSHIPS)) facts[`${base}/rel${x}`] = bool(x === r)
        continue
      }
      if (k === 'taxId') {
        const t = DEP_TAX_IDS[v]
        if (!t) throw new Error(`dependents[${i}].taxId must be one of ${Object.keys(DEP_TAX_IDS).join(', ')}`)
        facts[`${base}/writableHasValidSsn`] = bool(t[0]); facts[`${base}/writableHasTin`] = bool(t[1])
        continue
      }
      if (!DEP_FIELDS[k]) throw new Error(`dependents[${i}] has a field this graph does not know: ${k}. Known: ${DEP_FIELD_NAMES.join(', ')}`)
      const [p, f] = DEP_FIELDS[k]; facts[`${base}/${p}`] = f(v)
    }
  })
  const items = (key, root, fields, special = () => false) => {
    const list = input[key] || []
    const ids = list.map((_, i) => stableId(key, i))
    facts[root] = { $type: W('Collection'), item: { items: ids } }
    list.forEach((r, i) => {
      const base = `${root}/#${ids[i]}`
      for (const [k, v] of Object.entries(r)) {
        if (v === undefined || v === null || v === '') continue
        if (special(base, k, v, i)) continue
        if (!fields[k]) throw new Error(`${key}[${i}] has a field this graph does not know: ${k}. Known: ${Object.keys(fields).join(', ')}${Y25 && /box13a|box14|box1c/.test(k) ? ' (that box is new on the 2026 form)' : ''}`)
        const [p, f] = fields[k]; facts[`${base}/${p}`] = f(v)
      }
    })
    return ids
  }
  const miscIds = items('misc', '/form1099Miscs', MISC_FIELDS)
  const kIds = items('k1099', '/form1099Ks', K_FIELDS)
  const saIds = items('sa1099', '/form1099Sas', SA_FIELDS, (base, k, v, i) => {
    if (k === 'code') {
      const c = String(v).trim()
      if (!['1', '2', '3', '4', '5', '6'].includes(c)) throw new Error(`sa1099[${i}].code must be the box 3 distribution code, 1 to 6`)
      for (const x of ['1', '2', '3', '4', '5', '6']) facts[`${base}/code${x}`] = bool(x === c)
      return true
    }
    if (k === 'account') {
      if (!SA_ACCOUNTS.includes(v)) throw new Error(`sa1099[${i}].account must be one of ${SA_ACCOUNTS.join(', ')} (box 5)`)
      facts[`${base}/archerOrMa`] = bool(v !== 'hsa'); return true
    }
    return false
  })
  ;(input.sa1099 || []).forEach((r, i) => {
    const base = `/form1099Sas/#${saIds[i]}`
    if (r.code === undefined) throw new Error(`sa1099[${i}] needs code (box 3 distribution code, usually 1)`)
    if (r.account === undefined) facts[`${base}/archerOrMa`] = bool(false)
  })
  const hsaIds = items('hsa', '/hsas', HSA_FIELDS)
  const isoIds = items('iso', '/isoExercises', ISO_FIELDS)
  const studentIds = items('students', '/students', STUDENT_FIELDS)
  const rentalIds = items('rentals', '/rentals', RENTAL_FIELDS)
  ;(input.rentals || []).forEach((r, i) => { if (r.propertyType === undefined) throw new Error(`rentals[${i}] needs propertyType (${Object.keys(RENTAL_TYPES).join(', ')})`) })
  if (input.amtCredit) {
    facts['/form8801WritableEntered'] = bool(true)
    for (const [k, v] of Object.entries(input.amtCredit)) {
      if (v === undefined || v === null || v === '') continue
      if (k === 'priorFilingStatus') {
        if (!STATUS[v]) throw new Error(`amtCredit.priorFilingStatus must be one of ${Object.keys(STATUS).join(', ')}`)
        facts['/form8801WritablePriorMfj'] = bool(v === 'mfj' || v === 'qss'); facts['/form8801WritablePriorMfs'] = bool(v === 'mfs'); facts['/form8801WritablePriorHoh'] = bool(v === 'hoh')
      } else if (k === 'specialCases') facts['/form8801WritableSpecialCases'] = bool(v)
      else if (AMT_CREDIT_MONEY.includes(k)) facts[`/form8801Writable${cap(k)}`] = money(v)
      else throw new Error(`amtCredit has a field this graph does not know: ${k}. Known: ${AMT_CREDIT_FIELD_NAMES.join(', ')}`)
    }
    if (input.amtCredit.priorFilingStatus === undefined && input.filingStatus) {
      const v = input.filingStatus
      facts['/form8801WritablePriorMfj'] = bool(v === 'mfj' || v === 'qss'); facts['/form8801WritablePriorMfs'] = bool(v === 'mfs'); facts['/form8801WritablePriorHoh'] = bool(v === 'hoh')
    }
  }
  for (const [who, nums] of Object.entries(input.form5329 || {})) {
    const P = { you: 'You', spouse: 'Spouse' }[who]
    if (!P) throw new Error(`form5329 has a person this graph does not know: ${who}. Known: you, spouse`)
    for (const [k, v] of Object.entries(nums || {})) {
      if (v === undefined || v === null || v === '') continue
      if (F5329_MONEY.includes(k) || F5329_Q_MONEY.includes(k)) facts[`/form5329${P}Writable${cap(k)}`] = money(v)
      else if (F5329_QUESTIONS.includes(k)) facts[`/form5329${P}Writable${cap(k)}`] = bool(v)
      else throw new Error(`form5329.${who} has a field this graph does not know: ${k}. Known: ${F5329_FIELD_NAMES.join(', ')}`)
    }
  }
  ;(input.iso || []).forEach((r, i) => { for (const k of ['shares', 'exercisePrice', 'fmvAtExercise']) if (r[k] === undefined || r[k] === null || r[k] === '') throw new Error(`iso[${i}] needs ${k} (Form 3921 boxes 5, 3 and 4)`) })
  for (const [who, nums] of Object.entries(input.form8606 || {})) {
    const W8606 = { you: 'You', spouse: 'Spouse' }[who]
    if (!W8606) throw new Error(`form8606 has a person this graph does not know: ${who}. Known: you, spouse`)
    for (const [k, v] of Object.entries(nums || {})) {
      if (v === undefined || v === null || v === '') continue
      if (k === 'planRothTaxable' || k === 'planRothNontaxable') { facts[`/writableForm8606${W8606}${k[0].toUpperCase() + k.slice(1)}`] = money(v); continue }
      if (k === 'hadRecentConversions') { facts[`/form8606${W8606}WritableHadRecentConversions`] = bool(v); continue }
      if (k === 'recentConversions') {   // { "2022": { taxable, nontaxable }, ... }: the four years before this one; years or parts left out are 0
        for (const slot of [1, 2, 3, 4]) for (const part of ['Taxable', 'Nontaxable']) facts[`/form8606${W8606}WritableConv${slot}${part}`] = money(0)
        for (const [yr, c] of Object.entries(v || {})) {
          const slot = Number(yr) - (YEAR - 5)
          if (!(slot >= 1 && slot <= 4)) throw new Error(`form8606.${who}.recentConversions: ${yr} is outside ${YEAR - 4}-${YEAR - 1} (this year's conversion comes from the 1099-Rs)`)
          for (const [part, amt] of Object.entries(c || {})) {
            if (!['taxable', 'nontaxable'].includes(part)) throw new Error(`form8606.${who}.recentConversions.${yr} has ${part}. Known: taxable, nontaxable`)
            facts[`/form8606${W8606}WritableConv${slot}${part === 'taxable' ? 'Taxable' : 'Nontaxable'}`] = money(amt)
          }
        }
        continue
      }
      if (!F8606_FIELDS[k]) throw new Error(`form8606.${who} has a field this graph does not know: ${k}. Known: ${F8606_FIELD_NAMES.join(', ')}`)
      facts[`/form8606${W8606}Writable${F8606_FIELDS[k]}`] = money(v)
    }
  }
  const morts = input.mortgages || []
  const mortIds = morts.map((_, i) => stableId('mortgages', i))
  facts['/mortgageReports'] = { $type: W('Collection'), item: { items: mortIds } }
  morts.forEach((m, i) => {
    for (const [k, v] of Object.entries(m)) {
      if (v === undefined || v === null || v === '') continue
      if (k === 'lender') { facts[`/mortgageReports/#${mortIds[i]}/lender`] = { $type: W('String'), item: String(v) }; continue }
      const b = k.replace(/^box/, '')
      if (!MORTGAGE_BOXES.includes(b) || !k.startsWith('box')) throw new Error(`mortgages[${i}] has a field this graph does not know: ${k}. Known: lender, ${MORTGAGE_BOXES.map(x => 'box' + x).join(', ')}`)
      facts[`/mortgageReports/#${mortIds[i]}/writableBox${b}`] = money(v)
    }
  })
  for (const [k, v] of Object.entries(input.deductions || {})) {
    if (!DED_ANSWERS[k]) throw new Error(`unknown deductions field "${k}". Known: ${DEDUCTION_FIELDS.join(', ')}`)
    if (v === undefined || v === null || v === '') continue
    const [p, f] = DED_ANSWERS[k]; for (const q of [p].flat().filter(q => FACT_META[q] || !Array.isArray(p))) facts[q] = f(v)
  }
  // Layer 10: gambling winnings/losses (Schedule 1 line 8b, Schedule A) and Form 6781 section 1256 net gain
  for (const [grp, fields] of Object.entries(OTHER_FIELDS)) for (const [k, v] of Object.entries(input[grp] || {})) {
    if (!fields[k]) throw new Error(`unknown ${grp} field "${k}". Known: ${Object.keys(fields).join(', ')}`)
    if (v === undefined || v === null || v === '') continue
    if (grp === 'gambling' && Number(v) < 0) throw new Error(`gambling.${k} is a total for the year and can't be negative: winnings and losses are entered separately`)
    facts[fields[k]] = money(v)
  }
  const intIds = coll('interest', '/interestReports', INT_BOXES)
  const divIds = coll('dividends', '/dividendReports', DIV_BOXES)
  for (const [k, v] of Object.entries(input.answers || {})) {
    if (!FILER_ANSWERS[k]) throw new Error(`unknown answer "${k}". Known: ${Object.keys(FILER_ANSWERS).join(', ')}`)
    const born = k.match(/BornBefore(196[12])$/)
    if (born && born[1] !== String(YEAR - 64)) throw new Error(`answers.${k} is the wrong year's age question: for ${YEAR} use ${k.replace(born[1], YEAR - 64)} (born before January 2, ${YEAR - 64})`)
    const [p, f] = FILER_ANSWERS[k]; facts[p] = f(v)
  }
  return { facts, intIds, divIds, saleIds, w2Ids, rIds, ssIds, vlIds, necIds, bizIds, depIds, miscIds, kIds, saIds, hsaIds, isoIds, studentIds, rentalIds }
}

function value(graph, p) {
  const r = graph.get(p)
  if (!r || !r.complete) return null          // incomplete (or only a placeholder): never guess
  const v = r.get
  if (typeof v === 'boolean') return v
  const s = v.toString()
  const frac = s.match(/^(-?\d+)\/(\d+)$/)   // a Rational, such as the Form 2441 line 8 rate
  if (frac) return Number(frac[1]) / Number(frac[2])
  const n = Number(s)
  return Number.isFinite(n) ? n : s
}

export function cite(ruleIds) {
  return [...new Set(ruleIds)].filter(id => RULE_BY_ID[id]).map(id => {
    const r = RULE_BY_ID[id]
    return {
      rule: id, kind: r.kind, statement: r.statement,
      sources: r.sources.map(s => ({ doc: s.doc, page: s.page ?? s._page, quote: s.quote, url: s._url, sha256: (s.sha256 || '').slice(0, 12) })),
    }
  })
}

// Writable facts that are questions for the filer (as opposed to numbers typed from a form)

const OUTPUT_LINES_ALL = [
  ['/form1040Line1a', 'Form 1040 line 1a, wages from W-2 box 1'],
  ['/form1040Line1e', 'Form 1040 line 1e, taxable dependent care benefits (Form 2441 line 26)'],
  ['/form1040Line1z', 'Form 1040 line 1z, total wages'],
  ['/form1040Line2a', 'Form 1040 line 2a, tax-exempt interest'],
  ['/form1040Line2b', 'Form 1040 line 2b, taxable interest'],
  ['/form1040Line3a', 'Form 1040 line 3a, qualified dividends'],
  ['/form1040Line3b', 'Form 1040 line 3b, ordinary dividends'],
  ['/form1040Line4a', 'Form 1040 line 4a, IRA distributions (only when part is not taxable)'],
  ['/form1040Line4b', 'Form 1040 line 4b, taxable IRA distributions'],
  ['/form8606YouLine15c', 'Form 8606 (you) line 15c, taxable part of traditional IRA payouts not converted'],
  ['/form8606YouLine18', 'Form 8606 (you) line 18, taxable part of conversions to a Roth IRA'],
  ['/form8606YouLine14', 'Form 8606 (you) line 14, basis carried to 2027 (keep this number)'],
  ['/form8606SpouseLine15c', 'Form 8606 (spouse) line 15c, taxable part of traditional IRA payouts not converted'],
  ['/form8606SpouseLine18', 'Form 8606 (spouse) line 18, taxable part of conversions to a Roth IRA'],
  ['/form8606SpouseLine14', 'Form 8606 (spouse) line 14, basis carried to 2027 (keep this number)'],
  ['/form8606YouLine25c', 'Form 8606 (you) line 25c, taxable part of nonqualified Roth IRA payouts'],
  ['/form8606SpouseLine25c', 'Form 8606 (spouse) line 25c, taxable part of nonqualified Roth IRA payouts'],
  ['/form5329YouLine1', 'Form 5329 (you) line 1, early payouts included in income (code 1 with an exception, code S, early Roth payouts and recapture)'],
  ['/form5329YouLine4', 'Form 5329 (you) line 4, additional tax on early payouts (10%; 25% on the SIMPLE IRA part)'],
  ['/form5329SpouseLine1', 'Form 5329 (spouse) line 1, early payouts included in income (code 1 with an exception, code S, early Roth payouts and recapture)'],
  ['/form5329SpouseLine4', 'Form 5329 (spouse) line 4, additional tax on early payouts (10%; 25% on the SIMPLE IRA part)'],
  ['/form1040Line5a', 'Form 1040 line 5a, pensions and annuities (only when part is not taxable)'],
  ['/form1040Line5b', 'Form 1040 line 5b, taxable pensions and annuities'],
  ['/form1040Line6a', 'Form 1040 line 6a, social security benefits (total of box 5)'],
  ['/form1040Line6b', 'Form 1040 line 6b, taxable social security benefits'],
  ['/form1040Line6d', 'Form 1040 line 6d box, married filing separately and lived apart all year'],
  ['/form1040Line7a', 'Form 1040 line 7a, capital gain or (loss)'],
  ['/form1040Line7bScheduleDNotRequired', 'Form 1040 line 7b, check "Schedule D not required"'],
  ['/form1040Line8', 'Form 1040 line 8, additional income from Schedule 1 (typed; 0 when there is no other income)'],
  ['/schedule1Line3', 'Schedule 1 line 3, business income or (loss) from Schedule C'],
  ['/schedule1Line5', 'Schedule 1 line 5, rental real estate and royalties (Schedule E line 26)'],
  ['/schedule1Line8b', 'Schedule 1 line 8b, gambling winnings (in full)'],
  ['/form6781Line8', 'Form 6781 line 8, section 1256 short-term part (40%)'],
  ['/form6781Line9', 'Form 6781 line 9, section 1256 long-term part (60%)'],
  ['/form1040Line9', 'Form 1040 line 9, total income'],
  ['/schedule1Line15', 'Schedule 1 line 15, deductible part of self-employment tax'],
  ['/schedule1Line18', 'Schedule 1 line 18, early withdrawal penalty'],
  ['/schedule1Line21', 'Schedule 1 line 21, student loan interest deduction'],
  ['/form1040Line10', 'Form 1040 line 10, adjustments to income'],
  ['/form1040Line11a', 'Form 1040 line 11a, adjusted gross income (added up from these forms)'],
  ['/adjustedGrossIncome', 'AGI used for deductions (added up, or typed when there is other income)'],
  ['/form1040Line25a', 'Form 1040 line 25a, withholding from W-2s'],
  ['/form1040Line25b', 'Form 1040 line 25b, withholding from these 1099s'],
  ['/form1040Line25c', 'Form 1040 line 25c, Additional Medicare Tax withheld (Form 8959 line 24)'],
  ['/schedule2Line5', 'Schedule 2 line 5, additional tax on early retirement payouts (code 1 with no exception, plus Form 5329 line 4)'],
  ['/schedule2Line18', 'Schedule 2 line 18, additional tax on excess contributions or missed required distributions (Form 5329)'],
  ['/schedule2Line4', 'Schedule 2 line 4, self-employment tax (Schedule SE line 12, both spouses)'],
  ['/schedule2Line11', 'Schedule 2 line 11, Additional Medicare Tax on self-employment income (Form 8959 line 18)'],
  ['/schedule2Line17b', 'Schedule 2 line 17b, Additional Medicare Tax (Form 8959)'],
  ['/schedule3Line11', 'Schedule 3 line 11, excess social security tax withheld'],
  ['/scheduleBRequired', 'Schedule B required'],
  ['/scheduleBLine1Total', 'Schedule B line 1 total before ABP adjustment'],
  ['/scheduleBAbpAdjustment', 'Schedule B ABP Adjustment (subtract)'],
  ['/scheduleBPartIIIRequired', 'Schedule B Part III (foreign accounts) must be answered'],
  ['/schedule3Line1', 'Schedule 3 line 1, foreign tax credit without Form 1116'],
  ['/form8960Line4a', 'Form 8960 line 4a, rental real estate and royalties (Schedule 1 line 5)'],
  ['/form8960Line8', 'Form 8960 line 8, total investment income (interest, dividends, rentals and royalties, capital gain or loss)'],
  ['/form8960Line12', 'Form 8960 line 12, net investment income'],
  ['/form8960Line15', 'Form 8960 line 15, modified AGI over the threshold'],
  ['/form8960Line17', 'Form 8960 line 17, net investment income tax (3.8% of the smaller of line 12 or 15)'],
  ['/schedule2Line6', 'Schedule 2 line 6, net investment income tax (Form 8960 line 17)'],
  ['/form6251Line1a', 'Form 6251 line 1a, Form 1040 line 14 less the senior deduction'],
  ['/form6251Line2a', 'Form 6251 line 2a, taxes (Schedule A line 7) or the standard deduction'],
  ['/form6251Line2g', 'Form 6251 line 2g, private activity bond interest'],
  ['/form6251Line2i', 'Form 6251 line 2i, incentive stock options exercised and kept'],
  ['/form6251Line4', 'Form 6251 line 4, alternative minimum taxable income'],
  ['/form6251Line5', 'Form 6251 line 5, exemption'],
  ['/form6251Line6', 'Form 6251 line 6'],
  ['/form6251Line7', 'Form 6251 line 7 (26%/28%, or Part III line 40)'],
  ['/form6251Line9', 'Form 6251 line 9, tentative minimum tax'],
  ['/form6251Line10', 'Form 6251 line 10, regular tax less the foreign tax credit'],
  ['/form6251Line11', 'Form 6251 line 11, alternative minimum tax'],
  ['/schedule2Line2', 'Schedule 2 line 2, alternative minimum tax (Form 6251 line 11)'],
  ['/form8995QualifiedReitDividends', '1099-DIV box 5 section 199A dividends (before the 45-day test)'],
  ['/form8995Line2', 'Form 8995 line 2, total qualified business income or (loss)'],
  ['/form8995Line6', 'Form 8995 line 6, qualified REIT dividends'],
  ['/form8995Line11', 'Form 8995 line 11, taxable income before the QBI deduction'],
  ['/form8995Line15', 'Form 8995 line 15'],
  ['/form8995Line16', 'Form 8995 line 16, $400 minimum deduction'],
  ['/form8995Line17', 'Form 8995 line 17, QBI deduction'],
  ['/form8995Line18', 'Form 8995 line 18, QBI loss carryforward'],
  ['/form8995Line19', 'Form 8995 line 19, REIT/PTP loss carryforward'],
  ['/form1040Line16', 'Form 1040 line 16, tax'],
  ['/form1040Line17', 'Form 1040 line 17, Schedule 2 line 3 (alternative minimum tax, figured here; 0 with a flag when taxable income was typed)'],
  ['/form1040Line18', 'Form 1040 line 18, lines 16 and 17'],
  ['/schedule8812Line14', 'Schedule 8812 line 14, child tax credit and credit for other dependents'],
  ['/form1040Line19', 'Form 1040 line 19, child tax credit and credit for other dependents'],
  ['/form2441Line11', 'Form 2441 line 11, credit for child and dependent care expenses'],
  ['/schedule3Line2', 'Schedule 3 line 2, child and dependent care credit'],
  ['/schedule1Form1099KEntry', 'Schedule 1, entry space above Part I: 1099-K amounts in error or for personal items sold at a loss (not income)'],
  ['/schedule1Line8f', 'Schedule 1 line 8f, taxable HSA distributions (Form 8889 line 16)'],
  ['/schedule1Line8i', 'Schedule 1 line 8i, prizes and awards (1099-MISC box 3)'],
  ['/schedule1Line8z', 'Schedule 1 line 8z, other income (1099-MISC boxes 3 and 8, HSA excess earnings)'],
  ['/schedule1Line13', 'Schedule 1 line 13, HSA deduction (Form 8889 line 13)'],
  ['/schedule2Line13c', 'Schedule 2 line 13c, additional 20% tax on HSA distributions (Form 8889 line 17b)'],
  ['/form8863Line19', 'Form 8863 line 19, nonrefundable education credits (after the Credit Limit Worksheet)'],
  ['/schedule3Line3', 'Schedule 3 line 3, education credits (Form 8863 line 19)'],
  ['/schedule3Line6b', 'Schedule 3 line 6b, credit for prior-year minimum tax (Form 8801 line 25)'],
  ['/schedule3Line8', 'Schedule 3 line 8, nonrefundable credits (lines 1, 2 and 3, and line 6b)'],
  ['/form1040Line20', 'Form 1040 line 20, Schedule 3 line 8'],
  ['/form1040Line21', 'Form 1040 line 21, lines 19 and 20'],
  ['/form1040Line22', 'Form 1040 line 22, line 18 less line 21'],
  ['/form1040Line27a', 'Form 1040 line 27a, earned income credit (EIC)'],
  ['/form1040Line28', 'Form 1040 line 28, additional child tax credit (Schedule 8812 line 27)'],
  ['/form1040Line29', 'Form 1040 line 29, American opportunity credit, refundable part (Form 8863 line 8)'],
  ['/form1040DigitalAssetQuestionYes', 'Form 1040 page 1 digital asset question: Yes'],
  ['/form1040Line12e', 'Form 1040 line 12e, standard deduction or itemized deductions'],
  ['/form1040Line12f', 'Form 1040 line 12f, charitable deduction for non-itemizers'],
  ['/form1040Line13a', 'Form 1040 line 13a, Schedule 1-A additional deductions (tips, overtime, car loan interest, seniors)'],
  ['/form1040Line13b', 'Form 1040 line 13b, qualified business income deduction'],
  ['/schedule1ALine15', 'Schedule 1-A line 15, qualified tips deduction'],
  ['/schedule1ALine27', 'Schedule 1-A line 27, qualified overtime deduction'],
  ['/schedule1ALine36', 'Schedule 1-A line 36, car loan interest deduction'],
  ['/schedule1ALine43', 'Schedule 1-A line 43, enhanced deduction for seniors'],
  ['/scheduleAGamblingLosses', 'Schedule A line 17a, deductible gambling losses (only if itemizing)'],
  ['/form1040Line14', 'Form 1040 line 14, total deductions'],
  ['/form1040Line15', 'Form 1040 line 15, taxable income (figured)'],
]
// Lines this year's graph has, labeled for this year (2025 has no line 12f)
const LABELS_2025 = { '/schedule2Line11': 'Schedule 2 line 11, Additional Medicare Tax (Form 8959 line 18: on wages and on self-employment income)',
  '/scheduleAGamblingLosses': 'Schedule A line 16, gambling losses up to gambling winnings (only if itemizing)' }
export const OUTPUT_LINES = OUTPUT_LINES_ALL.filter(([p]) => FACT_META[p] && !(Y25 && ['/form1040Line12f', '/schedule2Line17b'].includes(p)))
  .map(([p, l]) => [p, Y25 && LABELS_2025[p] ? LABELS_2025[p] : label(p, l)])
const SCHED_A_LINES = ['1', '3', '4', '5a', '5d', '5e', '7', '8a', '8b', '8c', '8d', '10', '15', '18']
const SCHED_D_LINES = [
  ...['1a', '1b', '2', '3'].map(l => [l, 'dEgh']), ['4', null], ['6', null], ['7', null],
  ...['8a', '8b', '9', '10'].map(l => [l, 'dEgh']), ['11', null], ['13', null], ['14', null], ['15', null], ['16', null], ['21', null],
]
export const BLOCKING_FLAGS = new Set(['/flagsNecMoreThanReceipts', '/flagsNecMoreThanReceiptsYou', '/flagsNecMoreThanReceiptsSpouse',
  '/flagsAgiMismatch', '/flagsIraContributionOverLimit', '/flagsIraContributionOverLimitYou', '/flagsIraContributionOverLimitSpouse'])
const FLAGS_ALL = [['/flagsEducationNo1098T', 'A student was left out of the education credits: no Form 1098-T (and no exception) or no ID number in time'],
  ['/flagsEducationScholarshipChoice', 'Scholarships cut the education credit: including part of a scholarship in the student\'s income can raise the credit (Pub. 970); the tool does not choose'],
  ['/flagsEducationNotAllowed', 'No education credit: married filing separately, someone can claim you as a dependent, modified AGI at or over the limit, or no valid ID number'],
  ['/flagsStudentLoanInTypedAgi', 'Student loan interest entered but AGI is typed: figure Schedule 1 line 21 yourself and include it in the AGI you typed'], ['/flagsTipsOverWageBase', 'A W-2 with tips has box 5 over $176,100: box 7 may understate tips; your Forms 4070 total may be more accurate (w2s[].qualifiedTips)'], ['/flagsMortgageInsuranceNotDeductible', 'A 1098 shows mortgage insurance premiums (box 5): not deductible for 2025, so they were left out'], ['/flagsMortgageInterestRefund', 'Form 1098 box 4 refund: may be income on Schedule 1 line 8z'], ['/flagsForm8283', 'Noncash charitable gifts over $500: attach Form 8283'], ['/flagsCheckAmt', 'AMT not figured because taxable income was typed: check Form 6251 (private activity bond interest or ISOs)'], ['/flagsAmtCreditLater', 'AMT from ISO exercises: keep Form 6251 and each AMT basis; a Form 8801 credit can come back in later years'], ['/flagsAmtCreditFromEarlierYears', 'ISO holder: a Form 8801 credit from AMT paid in an earlier year can lower this year\'s tax; enter amtCredit to figure it'], ['/flagsAmtConsiderItemizing', 'You owe AMT with the standard deduction: itemizing can lower the total'], ['/flagsNiitStateTaxNotAllocated', 'Form 8960 line 9b is 0: allocating state and local income tax to investment income can lower the NIIT'], ['/flagsQbiTyped', 'The QBI deduction (line 13b) was typed, not figured: Form 8995-A or K-1 amounts'], ['/flagsQbiCarryforward', 'Form 8995 loss carryforward: keep it for next year'], ['/flagsQbiMinimumCarryforward', "Last year's business loss took active QBI under $1,000, so no $400 minimum deduction. If that loss came from a business you did not materially participate in, it doesn't count here: check last year's Form 8995"],
  ['/flagsAgiTyped', 'AGI was typed because of other income: only the parts from these forms were checked'],
  ['/flagsGamblingLossesLostToStandardDeduction', 'Gambling losses only count if you itemize: with the standard deduction, all of the gambling winnings are taxed'],
  ['/flagsSection1256Disclosure', 'Form 6781 amounts entered: if these are prediction-market contracts, section 1256 treatment is not settled; consider disclosing on Form 8275'],
  ['/flagsAgiMismatch', 'The AGI you typed differs from what your forms add up to (line 11a)'],
  ['/flagsTaxableIncomeMismatch', 'The taxable income you typed differs from line 15 figured here'],
  ['/flagsEmployerOverWithheldSocialSecurity', 'An employer withheld too much social security tax: ask the employer for it back (or Form 843); it is not a credit on the return'],
  ['/flagsForm8889', 'W-2 box 12 code W: file Form 8889 for the HSA'],
  ['/flagsStockOptionIncome', 'W-2 box 12 code V: option income is already in wages; add it to the basis of those shares when sold'],
  ['/flagsSchedule1AMarriedSeparate', 'Married filing separately: the tips, overtime and senior deductions are not allowed (they would be on a joint return)'],
  ['/flagsAgeBoxesBelowAnswers', 'deductions.agedBlindBoxes counts fewer boxes than the birth-date answers imply: each filer 65 or older gets the extra standard deduction'],
  ['/flagsSeniorAgeBoxUnchecked', 'Born before January 2, 1962 but no age 65 box checked: the senior deduction is in addition to the extra standard deduction for age 65'],
  ['/flagsAdditionalMedicareRefund', 'Additional Medicare Tax was withheld but is not owed: line 25c returns it'],
  ['/flagsQcdNotACharityDeduction', 'A qualified charitable distribution is already left out of income: do not also deduct it on Schedule A'],
  ['/flagsSsLumpSumElection', 'A back payment for an earlier year is in the benefits: the lump-sum election (line 6c, Pub. 915) may lower line 6b; figured here without it'],
  ['/flagsSsRepaymentNotDeductible', 'Social security repayments exceed benefits by $3,000 or less: none taxable, and no deduction for the excess'],
  ['/flagsSsBox5Mismatch', 'An SSA-1099 or RRB-1099 box 5 is not box 3 minus box 4: check the form (box 5 was used)'],
  ['/flagsIraContributionOverLimit', 'Form 8606 line 1 is over $8,600, the most anyone can put in an IRA for 2026 ($7,500 under age 50): the excess has a 6% yearly tax (Form 5329)'],
  ['/flagsNecMoreThanReceipts', 'Your 1099-NEC, 1099-MISC and 1099-K business amounts add up to more than Schedule C line 1 gross receipts: line 1 must include them (attach a statement if a 1099 is wrong)'],
  ['/flagsForm4562', 'Depreciation on Schedule C line 13: attach Form 4562 (not checked here)'],
  ['/flagsEstimatedTax', 'Self-employment tax is owed and nothing was withheld for it: plan quarterly estimated payments (Form 1040-ES) for 2027'],
  ['/flagsCareExpensesNotQualifying', 'Care expenses were entered for someone who is not a qualifying person (a dependent qualifying child under 13); they were left out'],
  ['/flagsEicChildWithoutSsn', 'A child meets the EIC tests but has no valid SSN, or did not live with you in the U.S.: that child does not count toward the EIC'],
  ['/flagsMiscBox12', '1099-MISC box 12 deferrals with nothing in box 15: not income this year'],
  ['/flagsForm1099KEntry', 'Write the 1099-K amount in error or for personal items sold at a loss in the entry space at the top of Schedule 1; it is not income'],
  ['/flagsHsaLastMonthRule', 'HSA last-month rule used: stay eligible through the end of next year, or the extra becomes income plus a 10% tax'],
  ['/flagsHsaExcessWithdrawn', 'Take the HSA excess and its earnings out by the filing deadline; the earnings are income in the year you take them out'],
  ['/flagsHsaMedicalNotOnScheduleA', 'Medical expenses paid from the HSA (Form 8889 line 15) can\'t also be deducted on Schedule A'],
  ['/flagsStateTaxBelowW2', 'Schedule A line 5a typed is less than the state and local tax your W-2s show withheld'],
  ['/flagsAmtCreditCarryforward', 'Form 8801 line 26 is more than 0: keep it; it is next year\'s Form 8801 line 19'],
  ['/flagsAmtCreditNoRoomThisYear', 'A prior-year minimum tax credit exists, but this year\'s tentative minimum tax is at or above the regular tax: it all carries forward'],
  ['/flagsForm5329BirthOver5000', 'A birth or adoption exception over $5,000 on one payout: the limit is $5,000 per child'],
  ['/flagsForm5329ExceptionOverTaxable', 'A Form 5329 exception amount is larger than the payout\'s taxable part: only the taxable part was used'],
  ['/flagsIraDeductionNotFigured', 'Traditional IRA contributions entered: whether they are deductible (Schedule 1 line 20) is not figured; a deductible one means AGI has to be typed'],
  ['/flagsRentalExcluded', 'A home rented fewer than 15 days: that rent is not income and its expenses are not rental expenses'],
  ['/flagsRentalLossCarryforward', 'Part of the rental loss is not allowed this year: keep each property\'s unallowed amount for next year'],
  ['/flagsRentalDepreciation', 'Depreciation on Schedule E: Form 4562 for property placed in service this year; keep the depreciation record'],
  ['/flagsRentalNoDepreciation', 'Rental income with no depreciation: depreciation you could have taken still lowers your basis when you sell'],
  ['/flagsMiscRentsNotOnScheduleE', '1099-MISC rents or royalties are more than the rents and royalties entered on Schedule E']]
const FLAGS = FLAGS_ALL.filter(([p]) => FACT_META[p]).map(([p, l]) => [p, label(p, l)])
const STOPS = Object.keys(FACT_META).filter(p => p.startsWith('/stops') && p !== '/stopsAny')

/** Evaluate. Returns lines, worksheet, open questions, stops and flags, each with citations. */
export function evaluate(input) {
  const { facts, intIds, divIds, saleIds, w2Ids, rIds, ssIds, vlIds, necIds, bizIds, depIds, miscIds, kIds, saIds, hsaIds, isoIds, studentIds, rentalIds } = toFactGraphJson(input)
  const graph = fg.GraphFactory.fromJSON(dictionary, JSON.stringify(facts))
  const lines = OUTPUT_LINES.map(([p, label]) => {
    const v = value(graph, p)
    return { line: label, fact: p, value: v, status: v === null ? 'incomplete' : 'complete', rules: FACT_META[p]?.rules || [] }
  })
  const stops = STOPS.map(p => ({ fact: p, value: value(graph, p) }))
    .filter(s => s.value === true).map(s => ({ ...s, reason: FACT_META[s.fact].description, citations: cite(FACT_META[s.fact].rules) }))
  // Flags that mean a number on the return is missing or wrong (not just advice). While one is on, the
  // return is not complete and the form filler refuses: an agent reading complete: true as "done" would
  // otherwise file a return the IRS's own copy of a 1099 contradicts.
  const flags = FLAGS.map(([p, label]) => ({ fact: p, label, value: value(graph, p), ...(BLOCKING_FLAGS.has(p) ? { blocking: true } : {}) })).filter(f => f.value === true)
    .map(f => ({ ...f, citations: cite(FACT_META[f.fact].rules) }))
  const worksheet = []
  for (let i = 1; i <= 25; i++) { const p = `/qdcgtLine${i}`; if (FACT_META[p]) worksheet.push({ line: i, value: value(graph, p), what: FACT_META[p].description }) }

  // Open questions: a judgment fact is open when its "asked" fact is incomplete.
  const ask = (where, key, factPath, writablePath) => {
    if (value(graph, factPath) !== null) return null
    if (factPath !== writablePath && FACT_META[writablePath.replace(/#[0-9a-f-]{36}/, '*')] && value(graph, writablePath) !== null) return null   // already answered
    const m = FACT_META[writablePath.replace(/#[0-9a-f-]{36}/, '*')]
    if (!m) return null   // not a question in this year's graph
    return { where, answerKey: Y25 ? key.replace(/^prior2025/, 'priorYear').replace(/^form1040Line13b$/, 'qbiDeduction').replace(/BornBefore1962$/, 'BornBefore1961') : key, question: m.description, rules: m.rules }
  }
  const questions = [
    ...['hohConsideredUnmarried', 'hohHomeAndQualifyingPerson', 'qssSpouseDiedInTime', 'qssOtherConditions'].map(k => ask('answers', k, `/${k}`, FILER_ANSWERS[k][0])),
    ask('answers', 'hasForeignAccountOrTrust', '/hasForeignAccountOrTrust', '/hasForeignAccountOrTrust'),
      ask('answers', 'hasOutOfScopeInterestItems', '/hasOutOfScopeInterestItems', '/hasOutOfScopeInterestItems'),
    ask('answers', 'claimsSavingsBondEducationExclusion', '/claimsSavingsBondEducationExclusion', '/writableClaimsSavingsBondEducationExclusion'),
    ask('answers', 'foreignTaxOtherConditionsConfirmed', '/foreignTaxOtherConditionsConfirmed', '/foreignTaxWritableOtherConditionsConfirmed'),
    ...divIds.flatMap((id, i) => [
      ask(`dividends[${i}]`, 'holdingPeriodMet', `/dividendReports/#${id}/holdingPeriodMet`, `/dividendReports/#${id}/writableHoldingPeriodMet`),
      value(graph, `/dividendReports/#${id}/holdingPeriodMet`) !== false ? null : ask(`dividends[${i}]`, 'nonQualifyingPortionOf1b', `/dividendReports/#${id}/nonQualifyingPortionOf1b`, `/dividendReports/#${id}/writableNonQualifyingPortionOf1b`),
      ask(`dividends[${i}]`, 'box3ExceedsBasis', `/dividendReports/#${id}/box3ExceedsBasis`, `/dividendReports/#${id}/writableBox3ExceedsBasis`),
      ask(`dividends[${i}]`, 'box5HeldOver45Days', `/dividendReports/#${id}/box5HeldOver45Days`, `/dividendReports/#${id}/writableBox5HeldOver45Days`),
    ]),
    ask('answers', 'hasOtherIncomeOrAdjustments', '/hasOtherIncomeOrAdjustments', '/writableHasOtherIncomeOrAdjustments'),
    ask('answers', 'deferralsOverLimitAreCatchUp', '/deferralsOverLimitAreCatchUp', '/writableDeferralsOverLimitAreCatchUp'),
    ask('answers', 'iraBasisOrConversion', '/iraBasisOrConversion', '/writableIraBasisOrConversion'),
    ask('answers', 'ssLivedApartAllYear', '/ssLivedApartAllYear', '/writableSsLivedApartAllYear'),
    ask('answers', 'ssWorksheetExceptions', '/ssWorksheetExceptions', '/writableSsWorksheetExceptions'),
    ask('answers', 'ssLumpSumForEarlierYear', '/ssLumpSumForEarlierYear', '/writableSsLumpSumForEarlierYear'),
    ...['youBornBefore1962', 'spouseBornBefore1962', 'tipsQualify', 'schedule1AValidSsn', 'schedule1AOtherItems'].map(k =>
      ask('answers', k, `/${k}`, FILER_ANSWERS[k][0])),
    ...vlIds.flatMap((id, i) => ['newVehicle', 'assembledInUs', 'loanQualifies'].map(k =>
      ask(`vehicleLoans[${i}]`, k, `/vehicleLoans/#${id}/${k}`, `/vehicleLoans/#${id}/writable${k[0].toUpperCase() + k.slice(1)}`))),
    value(graph, '/ssBenefitsTotal') > 0 ? ask('answers', 'form1040Line8', '/form1040Line8', '/form1040WritableLine8') : null,
    ask('answers', 'ssOtherAdjustments', '/ssOtherAdjustments', '/writableSsOtherAdjustments'),
    ask('answers', 'iraSpecialCases', '/iraSpecialCases', '/writableIraSpecialCases'),
    ...['You', 'Spouse'].flatMap(W8606 => Object.entries(F8606_FIELDS).map(([k, l]) => k === 'contributionsMadeNextYear' && !(value(graph, `/form8606${W8606}Line1`) > 0) ? null :
      ask(`form8606.${W8606.toLowerCase()}`, k, `/form8606${W8606}${l}`, `/form8606${W8606}Writable${l}`))),
    ...['You', 'Spouse'].flatMap(W8606 => [ask(`form8606.${W8606.toLowerCase()}`, 'hadRecentConversions', `/form8606${W8606}HadRecentConversions`, `/form8606${W8606}WritableHadRecentConversions`),
      ...[1, 2, 3, 4].flatMap(k => ['Taxable', 'Nontaxable'].map(part => {
        const q = ask(`form8606.${W8606.toLowerCase()}`, `recentConversions.${YEAR - 5 + k}.${part.toLowerCase()}`, `/form8606${W8606}Conv${k}${part}`, `/form8606${W8606}WritableConv${k}${part}`)
        return q
      }))]),
    ...necIds.flatMap((id, i) => ['isSpouse', 'selfEmploymentIncome'].map(k =>
      ask(`nec[${i}]`, k, `/form1099Necs/#${id}/${k}`, `/form1099Necs/#${id}/writable${k[0].toUpperCase() + k.slice(1)}`))),
    ...bizIds.flatMap((id, i) => ['isSpouse', 'forProfit', 'specialCases', 'materiallyParticipated', 'allAtRisk', 'qbiOtherAdjustments'].map(k =>
      ask(`businesses[${i}]`, k, `/businesses/#${id}/${k}`, `/businesses/#${id}/writable${k[0].toUpperCase() + k.slice(1)}`))),
    ...rIds.flatMap((id, i) => ['rolledOver', 'qcd', 'rothFiveYearsMet', 'earlyExceptionClaimed', 'earlyExceptionAmount', 'earlyExceptionNumber', 'isSpouse5329', 'convertedToRoth', 'isSpouse8606'].map(k =>
      ask(`retirement[${i}]`, k, `/form1099Rs/#${id}/${k}`, `/form1099Rs/#${id}/writable${k[0].toUpperCase() + k.slice(1)}`))),
    ...w2Ids.flatMap((id, i) => [
      ask(`w2s[${i}]`, 'isSpouse', `/w2s/#${id}/isSpouse`, `/w2s/#${id}/writableIsSpouse`),
      ask(`w2s[${i}]`, 'nonqualifiedPensionInBox1', `/w2s/#${id}/nonqualifiedPensionInBox1`, `/w2s/#${id}/writableNonqualifiedPensionInBox1`),
    ]),
    ...depIds.flatMap((id, i) => {
      const b = `/dependents/#${id}`
      const need = [value(graph, `${b}/relChild`) === null ? { where: `dependents[${i}]`, answerKey: 'relationship', question: `How is this person related to you? One of ${Object.keys(DEP_RELATIONSHIPS).join(', ')}`, rules: ['dep.qualifying_child', 'dep.qualifying_relative'] } : null,
        value(graph, `${b}/age`) === null ? { where: `dependents[${i}]`, answerKey: 'age', question: FACT_META['/dependents/*/age'].description, rules: FACT_META['/dependents/*/age'].rules } : null]
      const qs = [...DEP_BOOLS, 'grossIncome'].map(k => ask(`dependents[${i}]`, k, `${b}/${k}`, `${b}/writable${cap(k)}`))
      const id1 = ask(`dependents[${i}]`, 'taxId', `${b}/hasValidSsn`, `${b}/writableHasValidSsn`) || ask(`dependents[${i}]`, 'taxId', `${b}/hasTin`, `${b}/writableHasTin`)
      if (id1) id1.question = `Taxpayer ID: ${Object.keys(DEP_TAX_IDS).join(', ')} (an SSN counts as "ssn" only if valid for work and issued by the due date)`
      return [...need, ...qs, id1]
    }),
    ...FAMILY_ANSWERS.filter(k => FACT_META[`/${k}`]).map(k => ask('answers', k, `/${k}`, FILER_ANSWERS[k][0])),
    ...QBI_ANSWERS.map(k => ask('answers', k, `/${k}`, FILER_ANSWERS[k][0])),
    ...NIIT_AMT_ANSWERS.map(k => ask('answers', k, `/${k}`, FILER_ANSWERS[k][0])),
    ...EDUCATION_ANSWERS.map(k => ask('answers', k, `/${k}`, FILER_ANSWERS[k][0])),
    ...LAYER17_19_ANSWERS.map(k => ask('answers', k, `/${k}`, FILER_ANSWERS[k][0])),
    ask('answers', 'rentalModifiedAgi', '/form8582MagiTyped', '/form8582WritableMagiTyped'),
    ask('amtCredit', 'specialCases', '/form8801SpecialCases', '/form8801WritableSpecialCases'),
    ...['You', 'Spouse'].flatMap(P => F5329_QUESTIONS.map(k => ask(`form5329.${P.toLowerCase()}`, k, `/form5329${P}${cap(k)}`, `/form5329${P}Writable${cap(k)}`))),
    ...[['misc', '/form1099Miscs', miscIds, ['isSpouse', 'box3Business', 'box3PrizeOrAward']], ['k1099', '/form1099Ks', kIds, ['isSpouse', 'allBusiness', 'gainSalesEntered']],
        ['sa1099', '/form1099Sas', saIds, ['isSpouse']], ['hsa', '/hsas', hsaIds, HSA_QUESTIONS], ['iso', '/isoExercises', isoIds, ISO_QUESTIONS],
        ['students', '/students', studentIds, STUDENT_QUESTIONS], ['rentals', '/rentals', rentalIds, RENTAL_QUESTIONS]].flatMap(([key, root, ids, ks]) =>
      ids.flatMap((id, i) => ks.map(k => ask(`${key}[${i}]`, k, `${root}/#${id}/${k}`, `${root}/#${id}/writable${cap(k)}`)))),
    value(graph, '/filingStatus') === null ? { where: 'filingStatus', answerKey: 'filingStatus', question: 'Filing status (single, mfj, mfs, hoh, qss)', rules: [] } : null,
  ].filter(Boolean)
  const needsForTax = value(graph, '/taxableIncomeUsed') === null && value(graph, '/taxableIncome') === null
    ? [{ where: 'answers', answerKey: 'taxableIncome', question: 'Form 1040 line 15 taxable income. Figured automatically once AGI and the deduction questions are complete; type it only to check a number you already have. Needed for line 16 and Schedule 3 line 1.', rules: FACT_META['/taxableIncome'].rules }] : []
  const SALE_Q = [['isEmployerStock', 'writableIsEmployerStock'], ['correctBasis', 'writableCorrectBasis'], ['ownBasis', 'writableOwnBasis']]
  for (const [i, id] of saleIds.entries()) {
    const b = `/sales/#${id}`
    for (const f of ['form', 'term', 'proceeds']) {
      const p = f === 'proceeds' ? `${b}/writableProceeds` : `${b}/${f}`
      if (value(graph, p) === null) questions.push({ where: `sales[${i}]`, answerKey: f, question: FACT_META[p.replace(/#[0-9a-f-]{36}/, '*')].description, rules: FACT_META[p.replace(/#[0-9a-f-]{36}/, '*')].rules })
    }
    for (const [k, w] of SALE_Q) { const q = ask(`sales[${i}]`, k, `${b}/${k}`, `${b}/${w}`); if (q) questions.push(q) }
  }
  for (const k of ['canBeClaimedAsDependent', 'spouseItemizes', 'mortgageSpecialSituations', 'hasExcludedForeignIncome', 'giftsOfAppreciatedProperty', 'hasOtherItemizedDeductions', 'cashGiftsEligibleForLine12f']) {
    if (!FACT_META[`/${k}`]) continue
    const q = ask('deductions', k, `/${k}`, DED_ANSWERS[k][0]); if (q) questions.push(q)
  }
  for (const t of ['/qbiTyped', '/qbiTypedTopBracket'].filter(t => FACT_META[t])) {   // the typed QBI deduction, under its input name
    const q = ask('deductions', 'form1040Line13b', t, '/writable' + t.slice(1, 2).toUpperCase() + t.slice(2)); if (q) questions.push(q)
  }
  for (const k of ['hasOtherScheduleDItems', 'hasCapitalLossCarryover', 'anyEmployerStockSales', 'hasUnreportedWashSale', 'prior2025Line15', 'prior2025SchedDLine21', 'prior2025SchedDLine7', 'prior2025SchedDLine15']) {
    if (k.startsWith('prior2025') && value(graph, '/hasCapitalLossCarryover') !== true) continue   // asked once the carryover answer is yes
    const w = FILER_ANSWERS[k][0]; const q = ask('answers', k, `/${k}`, w); if (q) questions.splice(questions.length - (questions.at(-1)?.answerKey === 'filingStatus' ? 1 : 0), 0, q)
  }
  const uniqQ = questions
  const saleRows = saleIds.map((id, i) => {
    const b = `/sales/#${id}`
    const direct = value(graph, `${b}/directToScheduleD`)
    return { sale: i, description: input.sales[i].description ?? null,
      form8949_box: value(graph, `${b}/form8949Box`),
      route: direct === null ? null : direct ? `Schedule D line ${value(graph, `${b}/isShort`) ? '1a' : '8a'} (no Form 8949 needed)` : `Form 8949 box ${value(graph, `${b}/form8949Box`)}`,
      d_proceeds: value(graph, `${b}/proceeds`), e_basis: value(graph, `${b}/basisForColumnE`), g_adjustment: value(graph, `${b}/adjustment`),
      g_codes: [value(graph, `${b}/washSaleDisallowed`) > 0 ? 'W' : null, (value(graph, `${b}/basisCorrection`) || value(graph, `${b}/washBasisAdded`) > 0) ? 'B' : null].filter(Boolean).join('') || null,
      h_gain_or_loss: value(graph, `${b}/gainOrLoss`) }
  })
  const schedD = value(graph, '/scheduleDRequired') ? SCHED_D_LINES.map(([l, cols]) => cols
    ? { line: l, d: value(graph, `/scheduleDLine${l}d`), e: value(graph, `/scheduleDLine${l}e`), g: value(graph, `/scheduleDLine${l}g`), h: value(graph, `/scheduleDLine${l}h`) }
    : { line: l, h: value(graph, `/scheduleDLine${l}`) }) : null

  // Rules that actually changed the capital gain line, listed first so a disagreement cites them.
  const active = []
  if (saleRows.some(r => r.g_codes?.includes('B'))) active.push('sale.employer_stock_basis')
  if (saleRows.some(r => r.g_codes?.includes('W'))) active.push('sale.wash_sale')
  if (saleIds.some(id => value(graph, `/sales/#${id}/washSaleFound`) > 0)) active.push('sale.wash_found')
  if (saleIds.some(id => value(graph, `/sales/#${id}/washBasisAdded`) > 0)) active.push('sale.wash_basis')
  if (saleIds.some(id => value(graph, `/sales/#${id}/hasReportedBasis`) === false)) active.push('sale.missing_basis')
  if (value(graph, '/scheduleDLine21') < 0 && value(graph, '/scheduleDLine16') < value(graph, '/scheduleDLine21')) active.push('schedD.loss_limit')
  if ((value(graph, '/scheduleDLine6') || 0) + (value(graph, '/scheduleDLine14') || 0) > 0) active.push('schedD.carryover_in')
  if (saleIds.length) active.push('sale.gain', 'schedD.lines', 'schedD.to_line7a')
  for (const l of lines) if (['/form1040Line7a', '/form1040Line16'].includes(l.fact) && active.length) l.rules = [...new Set([...active, ...l.rules])]
  if (value(graph, '/itemizes')) {
    const schedARules = SCHED_A_LINES.filter(l => value(graph, `/scheduleALine${l}`) > 0).flatMap(l => FACT_META[`/scheduleALine${l}`]?.rules || [])
    for (const l of lines) if (l.fact === '/form1040Line12e') l.rules = [...new Set([...l.rules, ...schedARules])]
  }
  const usedRules = new Set(lines.filter(l => l.value !== null && l.value !== false && l.value !== 0).flatMap(l => l.rules))
  const result = {
    tax_year: YEAR,
    complete: uniqQ.length === 0 && stops.length === 0 && !flags.some(f => f.blocking),
    not_complete_because: [uniqQ.length ? `${uniqQ.length} open question(s)` : null, stops.length ? `${stops.length} situation(s) outside what this tool covers` : null,
      ...flags.filter(f => f.blocking).map(f => `Fix first: ${f.label}`)].filter(Boolean),
    stops, questions: uniqQ, optional_inputs: needsForTax, flags,
    lines: lines.map(({ rules, ...l }) => ({ ...l, rules })),
    scheduleDRequired: value(graph, '/scheduleDRequired'),
    sales: saleRows.length ? saleRows : undefined,
    scheduleD: schedD,
    deductions: value(graph, '/deductionsInScope') ? {
      standardDeduction: value(graph, '/standardDeduction'),
      itemizedDeductions: value(graph, '/scheduleALine18'),
      line12fIfStandard: Y25 ? undefined : value(graph, '/line12fIfNotItemizing'),
      itemizes: value(graph, '/itemizes'),
      scheduleA: Object.fromEntries(SCHED_A_LINES.filter(l => !(Y25 && l === '8d')).map(l => [Y25 ? YMAP.lines.scheduleA[l] || l : l, value(graph, `/scheduleALine${l}`)])),
      saltWorksheetLine9: value(graph, '/saltWorksheetLine9'),
    } : 'not figured yet: AGI is needed. Enter W-2s and answer hasOtherIncomeOrAdjustments (if true, also give deductions.adjustedGrossIncome)',
    [`capitalLossCarriedTo${YEAR + 1}`]: value(graph, '/scheduleDLossCarriedTo2027') || undefined,
    qdcgt_worksheet: value(graph, '/qdcgtApplies') ? worksheet : null,
    scheduleC: bizIds.length ? bizIds.map((id, i) => ({ business: i, name: input.businesses[i].name ?? null,
      ...Object.fromEntries(['1', '3', '5', '7', '9', '13', '24b', '28', '29', '30', '31'].map(l => [`line${l}`, value(graph, `/businesses/#${id}/line${l}`)])) })) : undefined,
    scheduleSE: ['You', 'Spouse'].some(w => value(graph, `/scheduleSE${w}Line2`)) ? Object.fromEntries(['You', 'Spouse'].map(w => [w.toLowerCase(),
      Object.fromEntries(['2', '4a', '6', '8a', '9', '10', '11', '12', '13'].map(l => [`line${l}`, value(graph, `/scheduleSE${w}Line${l}`)]))])) : undefined,
    form8889: hsaIds.length ? hsaIds.map((id, i) => ({ hsa: i, whose: value(graph, `/hsas/#${id}/isSpouse`) ? 'spouse' : 'you',
      line1: value(graph, `/hsas/#${id}/line1Family`) === null ? null : value(graph, `/hsas/#${id}/line1Family`) ? 'family' : 'self-only',
      ...Object.fromEntries(['contributions:line2', 'line3', 'archerMsaContributions:line4', 'line5', 'line6', 'line7', 'line8', 'line9', 'fundingDistribution:line10', 'line11', 'line12', 'line13',
        'line14a', 'line14b', 'line14c', 'qualifiedMedicalExpenses:line15', 'line16', 'line17a', 'line17b'].map(x => { const [f, l] = x.includes(':') ? x.split(':') : [x, x]; return [l, value(graph, `/hsas/#${id}/${f}`)] })),
      excessContribution: value(graph, `/hsas/#${id}/excess`) })) : undefined,
    form8995: value(graph, '/form8995Needed') ? form8995Out(graph, bizIds, input) : undefined,
    form8960: value(graph, '/form8960Needed') ? Object.fromEntries(['1', '2', '5a', '5d', '8', '9b', '11', '12', '13', '14', '15', '16', '17'].map(l => [l, value(graph, `/form8960Line${l}`)])) : undefined,
    form6251: value(graph, '/form6251Figured') && (value(graph, '/form6251Line6') > 0 || isoIds.length || value(graph, '/form6251Line2g') > 0) ? {
      needed: value(graph, '/form6251Needed'), partIII: value(graph, '/form6251PartIIIApplies'),
      lines: Object.fromEntries(['1a', '1b', '2a', '2g', '2i', '4', '5', '6', '7', '8', '9', '10', '11'].map(l => [l, value(graph, `/form6251Line${l}`)])),
      partIIILines: value(graph, '/form6251PartIIIApplies') && value(graph, '/form6251Line6') > 0
        ? Object.fromEntries(['12', '13', '14', '15', '16', '17', '18', '19', '20', '21', '22', '23', '24', '25', '26', '27', '28', '29', '30', '31', '32', '33', '34', '38', '39', '40'].map(l => [l, value(graph, `/form6251Line${l}`)])) : undefined,
      iso: isoIds.length ? isoIds.map((id, i) => ({ iso: i, spread: value(graph, `/isoExercises/#${id}/bargainElement`), line2i: value(graph, `/isoExercises/#${id}/line2iAmount`),
        amtBasis: value(graph, `/isoExercises/#${id}/amtBasis`), note: 'AMT basis = price paid + the line 2i amount. Keep it with Form 3921: it sets the AMT gain when you sell.' })) : undefined,
    } : undefined,
    form8863: studentIds.length ? form8863Out(graph, studentIds, input) : undefined,
    form8801: input.amtCredit ? form8801Out(graph) : undefined,
    form5329: value(graph, '/form5329Needed') ? form5329Out(graph) : undefined,
    scheduleE: rentalIds.length ? scheduleEOut(graph, rentalIds, input) : undefined,
    studentLoanWorksheet: value(graph, '/studentLoanInterestPaid') > 0 ? { line1: value(graph, '/studentLoanLine1'), line4: value(graph, '/studentLoanLine4'),
      line6: value(graph, '/studentLoanLine6'), line7: thousandths(value(graph, '/studentLoanLine7Times1000')), line8: value(graph, '/studentLoanLine8'),
      line9: value(graph, '/schedule1Line21'), toSchedule1Line21: value(graph, '/schedule1Line21') } : undefined,
    form1099K: kIds.length ? kIds.map((id, i) => ({ k1099: i, box1a: value(graph, `/form1099Ks/#${id}/box1a`), business: value(graph, `/form1099Ks/#${id}/businessAmount`),
      schedule1Entry: value(graph, `/form1099Ks/#${id}/schedule1Entry`), personalGain: value(graph, `/form1099Ks/#${id}/personalGainPart`) })) : undefined,
    family: depIds.length || value(graph, '/form1040Line27a') > 0 || value(graph, '/form2441Line12') > 0 ? {
      dependents: depIds.map((id, i) => { const b = `/dependents/#${id}`
        return { dependent: i, name: input.dependents[i].name ?? null, qualifyingChild: value(graph, `${b}/isQualifyingChild`), qualifyingRelative: value(graph, `${b}/isQualifyingRelative`),
          dependent_: value(graph, `${b}/isDependent`), childTaxCredit: value(graph, `${b}/ctcChild`), otherDependentCredit: value(graph, `${b}/odcDependent`),
          eicChild: value(graph, `${b}/eicChild`), careQualifyingPerson: value(graph, `${b}/careQualifyingPerson`) } }),
      schedule8812: Object.fromEntries(['3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14', '16a', '16b', '17', '18a', '19', '20', '21', '22', '23', '24', '25', '26', '27']
        .map(l => [`line${l}`, value(graph, `/schedule8812Line${l}`)])),
      schedule8812PartIIB: value(graph, '/schedule8812LinepartIIB'),
      eic: { earnedIncome: value(graph, '/creditsEarnedIncome'), children: value(graph, '/eicChildren'), investmentIncome: value(graph, '/eicInvestmentIncome'),
        byEarnedIncome: value(graph, '/eicByEarnedIncome'), byAgi: value(graph, '/eicByAgi'), beforeEligibility: value(graph, '/eicTentative'),
        eligible: value(graph, '/eicFilerEligible'), line27a: value(graph, '/form1040Line27a') },
      form2441: Object.fromEntries(['3', '4', '5', '6', '7', '8', '9a', '10', '11', '12', '15', '16', '17', '18', '19', '20', '21', '25', '26', '27', '29', '30', '31']
        .map(l => [`line${l}`, value(graph, `/form2441Line${l}`)])),
    } : undefined,
    social_security_worksheet: value(graph, '/ssBenefitsWorksheetLine1') > 0
      ? Array.from({ length: 18 }, (_, i) => ({ line: i + 1, value: value(graph, `/ssBenefitsWorksheetLine${i + 1}`), what: FACT_META[`/ssBenefitsWorksheetLine${i + 1}`].description }))
      : undefined,
    citations: cite([...usedRules]),
  }
  // Hidden reader for the form filler: any computed fact by path (null when not figured). Not part of the JSON output.
  Object.defineProperty(result, 'fact', { value: p => value(graph, p), enumerable: false })
  return result
}

const SALE_BOXES = {
  B: { '1d': 'writableProceeds', '1e': 'writableReportedBasis', '1f': 'writableMarketDiscount', '1g': 'writableWashSale', '2': 'term', '3': 'writableCollectiblesOrQofBox', '4': 'writableWithholding', '5': 'writableOwnBasis', '7': 'writableLossNotAllowedBox', '12': 'writableBasisReportedToIrs' },
  DA: { '1f': 'writableProceeds', '1g': 'writableReportedBasis', '1h': 'writableMarketDiscount', '1i': 'writableWashSale', '2': 'writableBasisReportedToIrs', '3b': 'writableCollectiblesOrQofBox', '4': 'writableWithholding', '5': 'writableLossNotAllowedBox', '6': 'term' },
}
export const SALE_BOX_LIST = Object.fromEntries(Object.entries(SALE_BOXES).map(([k, v]) => [k, Object.keys(v)]))

/** Which rules govern a given form box. */
export function rulesForBox(form, box) {
  const f = form.toUpperCase().replace(/^1099-?/, '')
  const b = String(box).toLowerCase().replace(/^box\s*/, '')
  let p
  if (f === 'W-2' || f === 'W2') {
    const code = b.replace(/^12\s*(code\s*)?/, '').toUpperCase()
    p = /^12/.test(b) && code ? `/w2s/*/box12${code}` : b === '17' || b === '19' ? '/w2s/*/stateLocalTax' : b === '13' ? '/w2s/*/statutoryEmployee' : `/w2s/*/box${b}`
    const meta = FACT_META[p]
    if (!meta) return null
    return { form: 'W-2', box, description: meta.description, citations: cite(meta.rules) }
  }
  if (/^(SSA|RRB)-?1099$/.test(f)) {
    const isRrb = f.startsWith('RRB')
    const m = { '3': 'box3', '4': 'box4', '5': 'box5', [isRrb ? '10' : '6']: 'withholding' }
    p = m[b] ? `/ssaReports/*/${m[b]}` : null
    const meta = p && FACT_META[p]
    if (!meta) return null
    return { form: isRrb ? 'RRB-1099' : 'SSA-1099', box, description: meta.description, citations: cite(meta.rules) }
  }
  if (f === 'R') {
    const m = { '1': 'box1', '2a': 'box2a', '2b': 'box2bNotDetermined', '3': 'box3', '4': 'box4', '5': 'box5', '7b': 'box7bIra', '7c': 'box7cTrump', '14': 'stateLocalTax', '17': 'stateLocalTax' }
    const code = b.replace(/^7a?\s*(code\s*)?/, '').toUpperCase()
    p = m[b] ? `/form1099Rs/*/${m[b]}` : /^7a?/.test(b) && code ? `/form1099Rs/*/code${R_CODES.includes(code) ? code : 'Other'}` : null
    const meta = p && FACT_META[p]
    if (!meta) return null
    return { form: '1099-R', box, description: meta.description, citations: cite(meta.rules) }
  }
  if (f === 'INT' || f === 'DIV') p = `${f === 'INT' ? '/interestReports' : '/dividendReports'}/*/box${b}`
  else if (SALE_BOXES[f]?.[b]) p = `/sales/*/${SALE_BOXES[f][b]}`
  else return null
  const meta = FACT_META[p]
  if (!meta) return null
  return { form: `1099-${f}`, box, description: meta.description, citations: cite(meta.rules) }
}

export const DICTIONARY_INFO = { modules: fs.readdirSync(GRAPH_DIR).filter(f => f.endsWith('.xml')), facts: Object.keys(FACT_META).length, engineCommit: fs.readFileSync(path.join(ROOT, 'engine', 'FACT_GRAPH_COMMIT'), 'utf8').trim() }

// Form 8995 in form order. Line 1 splits each person's SE tax deduction over that person's profitable businesses in
// proportion to profit (a judgment call; line 2, the total, doesn't depend on it). Business names are the filer's own labels.
function form8995Out(graph, bizIds, input) {
  const L = l => value(graph, `/form8995Line${l}`)
  const rows = bizIds.map((id, i) => ({ business: i, name: input.businesses[i].name ?? null, spouse: value(graph, `/businesses/#${id}/isSpouse`) === true,
    line31: value(graph, `/businesses/#${id}/line31`) ?? 0, other: value(graph, `/businesses/#${id}/qbiOtherAdjustments`) ?? 0 })).filter(r => r.line31 !== 0)
  for (const who of ['You', 'Spouse']) {
    const mine = rows.filter(r => r.spouse === (who === 'Spouse') && r.line31 > 0)
    const se = value(graph, `/scheduleSE${who}Line13`) ?? 0; const tot = mine.reduce((a, r) => a + r.line31, 0)
    let left = se
    mine.forEach((r, k) => { const share = k === mine.length - 1 ? left : Math.round(se * r.line31 / tot); left -= share; r.seShare = share })
  }
  const line1 = rows.map(r => ({ business: r.business, name: r.name, qbi: Math.round(r.line31 - (r.seShare ?? 0) - r.other),
    from: `Schedule C line 31 ${r.line31} less SE tax deduction share ${r.seShare ?? 0}` + (r.other ? ` and health insurance/retirement ${r.other}` : '') }))
  const lines = Object.fromEntries(['2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14', '15', '16', '17', '18', '19']
    .filter(l => FACT_META[`/form8995Line${l}`]).map(l => [`line${Y25 ? ({ 18: '16', 19: '17' }[l] ?? l) : l}`, L(l)]))
  return { line1, lines, deduction: value(graph, '/form8995Deduction'), toForm1040: Y25 ? 'line 13a' : 'line 13b',
    note: 'Line 1 splits each person\'s SE tax deduction over their profitable businesses in proportion to profit; only the total on line 2 is used.' }
}

// Layer 17: Form 8801 in form order (Part III only when last year used the QDCGT worksheet)
function form8801Out(graph) {
  const L = l => value(graph, `/form8801Line${l}`)
  const part3 = value(graph, '/form8801PartIII')
  return { lines: Object.fromEntries(['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14', '15', '16', '17', '18', '19', '20', '21', '22', '23', '24', '25', '26'].map(l => [`line${l}`, L(l)])),
    partIII: part3 ? Object.fromEntries(['27', '28', '30', '31', '32', '33', '34', '35', '36', '37', '38', '39', '40', '41', '42', '43', '44', '45', '46', '47', '48', '49', '53', '54', '55'].map(l => [`line${l}`, L(l)])) : undefined,
    toSchedule3Line6b: value(graph, '/schedule3Line6b'), carryforwardToNextYear: L('26'),
    note: 'Lines 1-21 use last year\'s numbers and last year\'s amounts; keep line 26 for next year\'s line 19.' }
}
// Layer 18: Form 5329 per person, only the parts that have numbers
function form5329Out(graph) {
  const out = {}
  for (const W of ['You', 'Spouse']) {
    if (!value(graph, `/form5329${W}Needed`)) continue
    const L = l => value(graph, `/form5329${W}Line${l}`)
    const part = ls => Object.fromEntries(ls.map(l => [`line${l}`, L(l)]))
    out[W.toLowerCase()] = { partI: L('1') ? part(['1', '2', '3', '4']) : undefined,
      partIII: L('16') || L('9') ? part(['9', '10', '11', '12', '13', '14', '15', '16', '17']) : undefined,
      partIV: L('24') || L('18') ? part(['18', '19', '20', '21', '22', '23', '24', '25']) : undefined,
      partVII: L('48') || L('42') ? part(['42', '43', '44', '45', '46', '47', '48', '49']) : undefined,
      partIX: L('55') ? part(['52a', '52b', '53a', '53b', '54a', '54b', '55']) : undefined,
      rothLimit: value(graph, `/form5329${W}RothLimit`) }
  }
  out.toSchedule2Line5 = value(graph, '/schedule2Line5'); out.toSchedule2Line18 = Y25 ? undefined : value(graph, '/schedule2Line18')
  out.note = 'Exception numbers on line 2 are the filer\'s own; the tool checks the number fits the account type but never picks one.'
  return out
}
// Layer 19: Schedule E Part I by property, the totals, and Form 8582 when a rental shows a loss
function scheduleEOut(graph, rentalIds, input) {
  const properties = rentalIds.map((id, i) => { const b = `/rentals/#${id}`
    return { property: i, name: input.rentals[i].name ?? null, type: value(graph, `${b}/propertyType`), excluded: value(graph, `${b}/excluded`) || undefined,
      line3: value(graph, `${b}/line3`), line4: value(graph, `${b}/line4`), line20: value(graph, `${b}/line20`), line21: value(graph, `${b}/line21`),
      line22: value(graph, `${b}/isRental`) ? value(graph, `${b}/line22`) : undefined, unallowedCarriedForward: value(graph, `${b}/unallowed`) || undefined } })
  const S = l => value(graph, `/scheduleELine${l}`)
  const has8582 = value(graph, '/form8582Line1b') > 0 || value(graph, '/form8582Line1c') > 0
  return { properties, line23a: S('23a'), line23b: S('23b'), line23c: S('23c'), line23d: S('23d'), line23e: S('23e'), line24: S('24'), line25: S('25'), line26: S('26'),
    toSchedule1Line5: value(graph, '/schedule1Line5'),
    form8582: has8582 ? Object.fromEntries(['1a', '1b', '1c', '1d', '3', '4', '5', '6', '7', '8', '9', '10', '11'].map(l => [`line${l}`, value(graph, `/form8582Line${l}`)])) : undefined,
    carryforwardToNextYear: value(graph, '/scheduleECarryforward') || undefined }
}

const thousandths = v => v === null || v === undefined ? null : Math.round(v) / 1000
// Form 8863 in form order: Part III per student (lines 27-31), then Parts I and II and the Credit Limit Worksheet
function form8863Out(graph, studentIds, input) {
  const L = l => value(graph, `/form8863Line${l}`)
  const students = studentIds.map((id, i) => { const b = `/students/#${id}`
    const counted = value(graph, `${b}/counted`), aotc = value(graph, `${b}/aotcEligible`)
    return { student: i, name: input.students[i].name ?? null, counted,
      credit: counted === null ? null : !counted ? 'left out' : aotc === null ? null : aotc ? 'American opportunity credit' : 'lifetime learning credit',
      adjustedExpenses: aotc ? value(graph, `${b}/adjustedAotc`) : value(graph, `${b}/adjustedLlc`),
      ...(aotc ? Object.fromEntries(['27', '28', '29', '30'].map(l => [`line${l}`, value(graph, `${b}/line${l}`)])) : { line31: value(graph, `${b}/line31`) }) } })
  const line4 = L('4')
  return { needed: value(graph, '/form8863Needed'), students,
    lines: { line1: L('1'), line2: L('2'), line3: L('3'), line4, line5: L('5'), line6: line4 > 0 ? thousandths(L('6Times1000')) : null, line7: L('7'),
      line7Box: value(graph, '/aotcRefundNotAllowed') === true, line8: L('8'), line9: L('9'), line10: L('10'), line11: L('11'), line12: L('12'),
      line13: L('2'), line14: L('3'), line15: L('15'), line16: L('5'), line17: L('15') > 0 ? thousandths(L('17Times1000')) : null, line18: L('18'),
      creditLimitWorksheetLine6: value(graph, '/form8863LimitLine6'), line19: L('19') },
    toForm1040Line29: L('8'), toSchedule3Line3: L('19'),
    note: 'The American opportunity credit is used whenever a student qualifies (it is always the larger). Lines 22a(4) EIN and student names/SSNs are yours to copy from Form 1098-T.' }
}

/** The filer-facing question behind an input path such as answers.k, deductions.k or dependents[0].k, in this year's words (for the answer check page). */
export function answerQuestion(p) {
  const parts = p.replace(/\[\d+\]/g, '/*').split(/[./]/).filter(Boolean)
  const k = parts[parts.length - 1], cap = k[0].toUpperCase() + k.slice(1)
  const tries = []
  if (parts.length === 2 && parts[0] === 'answers') tries.push(FILER_ANSWERS[k]?.[0], `/${k}`)
  else if (parts.length === 2 && parts[0] === 'deductions') tries.push(DED_ANSWERS[k]?.[0], `/${k}`)
  else if (parts.length >= 3 && parts[1] === '*') for (const l of [parts[0], parts[0] + 's']) tries.push(`/${l}/*/writable${cap}`, `/${l}/*/${k}`)
  for (const t of tries) { const d = t && FACT_META[t]?.description; if (d) return d.replace(/\s*\(only asked when relevant\)/, '') }
  return null
}
