#!/usr/bin/env node
// MCP server: checkable 1099-INT / 1099-DIV rules for tax year 2026.
// Every number comes from the IRS Fact Graph engine running graph/*.xml; every
// rule cites a word-for-word passage from a hash-pinned IRS document.
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js'
import { z } from 'zod'
// Every object refuses field names it doesn't know. Without this, zod drops them silently, so a misspelled
// key ("wages" for box1, "w2" for w2s) loses a whole form and the return comes out short with no warning.
const zo = shape => z.object(shape).strict()
import fs from 'node:fs'
import { importFiles, fromFdxJson } from './import_fdx.mjs'
import { importPriorReturn } from './import_prior.mjs'
import { checkInputs, INPUT_CHECKS_HOW_TO_USE } from './input_checks.mjs'
import { seal, trace, TOOL } from './provenance.mjs'
import { PRIVACY_NOTICE, PRIVACY_SHORT } from './privacy.mjs'
import { freshness, draftNotice, RULES_CHECKED } from './freshness.mjs'
import { ipPinAdvice, IP_PIN_SUGGESTION, SITUATIONS } from './ip_pin.mjs'
let pinSuggested = false   // tax1099_prepare suggests an IP PIN once per session, with the first finished return
const drafts = y => { const d = draftNotice(y ?? 2026); return d ? { based_on_draft_irs_forms: d } : {} }
import path from 'node:path'
import { createRequire } from 'node:module'
const require_ = createRequire(import.meta.url)
import { evaluate, INT_BOXES, DIV_BOXES, OUTPUT_LINES, SALE_BOX_LIST, W2_CODES, W2_INFO_CODES, R_CODES, R_OTHER_CODES, SC_EXPENSES } from './engine.mjs'
import * as E2026 from './engine.mjs'
// The same graph built against the 2025 forms (graph/ty2025, rules/ty2025): a separate engine instance
const E2025 = await import('./engine.mjs?year=2025')
const ENGINES = { 2025: E2025, 2026: E2026 }
const eng = y => ENGINES[y ?? 2026]
const taxYear = z.union([z.literal(2025), z.literal(2026)]).optional().describe('Tax year of the forms: 2026 (default; filed in 2027) or 2025 (filed in 2026, or an amendment). 2025 uses the final 2025 forms and amounts.')

const money = z.number().describe('Dollar amount exactly as printed on the form')
const intBox = Object.fromEntries(INT_BOXES.map(b => [`box${b}`, money.optional()]))
const divBox = Object.fromEntries(DIV_BOXES.map(b => [`box${b}`, money.optional()]))
const Input = {
  taxYear,
  filingStatus: z.enum(['single', 'mfj', 'mfs', 'hoh', 'qss']).describe('Filing status. qss = qualifying surviving spouse.'),
  w2s: z.array(zo({
    employer: z.string().optional(),
    isSpouse: z.boolean().optional().describe('Joint returns only: is this the spouse\'s W-2? Ask; never assume.'),
    box1: money.optional().describe('Box 1 wages, tips, other compensation. This, not box 3 or 5, is line 1a.'),
    box2: money.optional().describe('Box 2 federal income tax withheld'),
    box3: money.optional().describe('Box 3 social security wages'), box4: money.optional().describe('Box 4 social security tax withheld'),
    box5: money.optional().describe('Box 5 Medicare wages and tips'), box6: money.optional().describe('Box 6 Medicare tax withheld'),
    box7: money.optional().describe('Box 7 social security tips. For 2025 this is the tips figure for Schedule 1-A unless qualifiedTips is given.'),
    qualifiedTips: money.optional().describe('2025 only: tips from the employee\'s own records (Form 4070 or daily tip record) when they differ from box 7'),
    qualifiedOvertime: money.optional().describe('2025 only: the premium part of overtime (the "half" in time-and-a-half) from pay stubs or an employer statement; 2025 W-2s have no code TT'), box8: money.optional().describe('Box 8 allocated tips'),
    box10: money.optional().describe('Box 10 dependent care benefits'), box11: money.optional().describe('Box 11 nonqualified plans'),
    box12: z.union([z.array(zo({ code: z.string(), amount: money })), z.record(money)]).optional().describe(`Box 12 entries, e.g. [{code:"D",amount:5000}] (or {"D":5000}). Codes used: ${W2_CODES.join(', ')} (TP, TT and TA are 2026 only); information-only codes accepted and ignored: ${W2_INFO_CODES.join(', ')}`),
    statutoryEmployee: z.boolean().optional().describe('Box 13 "Statutory employee" checked'),
    stateLocalTax: money.optional().describe('Boxes 17 and 19 added together (all states and localities)'),
    nonqualifiedPensionInBox1: z.boolean().optional().describe('Only when box 11 has an amount: is any of box 1 a payout from a nonqualified or nongovernmental 457 plan?'),
  })).default([]).describe('One entry per Form W-2. Leave blank boxes out.'),
  retirement: z.array(zo({
    payer: z.string().optional(),
    box1: money.optional().describe('Box 1 gross distribution'),
    box2a: money.optional().describe('Box 2a taxable amount. Leave out if blank.'),
    box2bNotDetermined: z.boolean().optional().describe('Box 2b first box "Taxable amount not determined" checked'),
    box3: money.optional().describe('Box 3 capital gain'), box4: money.optional().describe('Box 4 federal income tax withheld'),
    box5: money.optional().describe('Box 5 employee contributions / Roth contributions / insurance premiums'),
    codes: z.union([z.string(), z.array(z.string())]).describe(`Box 7a distribution code(s) exactly as printed, e.g. "7", "1", "G", "4G" (or a list, as tax_import_forms returns them). Encoded: ${R_CODES.join(', ')}; others stop.`),
    ira: z.boolean().optional().describe('Box 7b IRA/SEP/SIMPLE checked'),
    trumpAccount: z.boolean().optional().describe('Box 7c Trump account checked'),
    stateLocalTax: money.optional().describe('Boxes 14 and 17 added together'),
    rolledOver: money.optional().describe('Amount the filer redeposited into an IRA or plan within 60 days. Ask; never assume.'),
    qcd: money.optional().describe('Traditional IRA only: amount paid directly to charity at age 70½ or older'),
    rothFiveYearsMet: z.boolean().optional().describe('Code T only: first Roth IRA contribution or conversion was for 2021 or earlier'),
    earlyExceptionClaimed: z.boolean().optional().describe('Code 1, J or S: filer qualifies for an exception to the 10% additional tax. Ask; never pick an exception for them.'),
    earlyExceptionAmount: money.optional().describe('Only with an exception: the part of the payout it covers (Form 5329 line 2)'),
    earlyExceptionNumber: z.number().int().optional().describe('Only with an exception: the Form 5329 exception number the FILER names (1-24 for 2026, 1-23 for 2025, or 99 for more than one)'),
    isSpouse5329: z.boolean().optional().describe("Joint return with Form 5329: true if this is the spouse's payout (Form 5329 is per person)"),
    convertedToRoth: money.optional().describe('Traditional IRA with Form 8606: part of box 1 moved into a Roth IRA (a conversion). Ask; box 2a does not show this.'),
    isSpouse8606: z.boolean().optional().describe("Joint return with Form 8606: true if this is the spouse's IRA (Form 8606 is per person)"),
  })).default([]).describe('One entry per Form 1099-R. Leave blank boxes out.'),
  vehicleLoans: z.array(zo({
    lender: z.string().optional(),
    interest: money.optional().describe('Interest paid in 2026 on this vehicle loan (Form 1098-VLI box 1, or the lender statement)'),
    deductedElsewhere: money.optional().describe('Part of that interest deducted on Schedule C, E or F'),
    newVehicle: z.boolean().optional().describe('Original use began with the filer or spouse (new, not used, not a lease buyout). Ask.'),
    assembledInUs: z.boolean().optional().describe('Final assembly in the United States (vehicle label or VIN plant code). Ask.'),
    loanQualifies: z.boolean().optional().describe('Loan taken out by the filer after 2024 to buy it for personal use, first lien on it, car/van/SUV/pickup/motorcycle under 14,000 lb, not a lease. Ask.'),
  })).default([]).describe('New-vehicle loans for the Schedule 1-A car loan interest deduction. Leave out if none.'),
  nec: z.array(zo({
    payer: z.string().optional(),
    isSpouse: z.boolean().optional().describe("Joint return: true if it is the spouse's 1099-NEC"),
    selfEmploymentIncome: z.boolean().optional().describe('Pay from the filer\'s own business or side work, done regularly for profit (Schedule C). Ask; false (hobby, one-off, misclassified employee) stops the tool.'),
    box1a: money.optional().describe('Box 1a nonemployee compensation (box 1 on 2025 forms)'), box1b: money.optional().describe('Box 1b cash tips (part of 1a)'),
    box1d: money.optional().describe('Box 1d overtime (part of 1a)'), box3: money.optional().describe('Box 3 excess golden parachute payments'),
    box4: money.optional().describe('Box 4 federal income tax withheld'),
  })).default([]).describe('One entry per Form 1099-NEC. Each one also needs a Schedule C under businesses whose grossReceipts include it.'),
  misc: z.array(zo({
    payer: z.string().optional(),
    isSpouse: z.boolean().optional().describe("Joint return: true if it is the spouse's 1099-MISC"),
    box1: money.optional().describe('Box 1 rents (Schedule E: the tool stops)'), box2: money.optional().describe('Box 2 royalties (Schedule E: the tool stops)'),
    box3: money.optional().describe('Box 3 other income'), box4: money.optional().describe('Box 4 federal income tax withheld'),
    box5: money.optional().describe('Box 5 fishing boat proceeds (Schedule C)'), box6: money.optional().describe('Box 6 medical and health care payments (Schedule C)'),
    box8: money.optional().describe('Box 8 substitute payments in lieu of dividends or interest (other income, not dividends)'),
    box9: money.optional(), box10: money.optional(), box11: money.optional(), box12: money.optional().describe('Box 12 section 409A deferrals (not income by itself)'),
    box13a: money.optional().describe('2026 only: box 13a cash tips (part of box 3)'), box14: money.optional().describe('2026 only: box 14 overtime (part of box 3)'),
    box15: money.optional().describe('Box 15 nonqualified deferred compensation (the tool stops)'),
    box3Business: z.boolean().optional().describe('Box 3 is pay from the filer\'s own business or side work (then add it to a Schedule C). Ask.'),
    box3PrizeOrAward: z.boolean().optional().describe('Box 3 is a prize or award (Schedule 1 line 8i); otherwise other income on line 8z. Ask.'),
  })).default([]).describe('One entry per Form 1099-MISC'),
  k1099: z.array(zo({
    filer: z.string().optional().describe('The payment app, card processor or marketplace'),
    isSpouse: z.boolean().optional().describe("Joint return: true if it is the spouse's 1099-K"),
    box1a: money.optional().describe('Box 1a gross amount: before fees, refunds and shipping. Not income by itself.'),
    box1c: money.optional().describe('2026 only: box 1c cash tips (part of 1a)'), box4: money.optional().describe('Box 4 federal income tax withheld'),
    allBusiness: z.boolean().optional().describe('All of box 1a was business sales or services. Ask; if false, give the parts below and the rest is business.'),
    errorPart: money.optional().describe('Not income at all: gifts, reimbursements, splitting bills, sent by mistake'),
    personalLossPart: money.optional().describe('Personal things sold for less than the filer paid'),
    personalGainPart: money.optional().describe('Personal things sold for more than the filer paid: also enter each as a sale (Form 8949 box C or F)'),
    otherPart: money.optional().describe('Rental, hobby or other income (the tool stops)'),
    gainSalesEntered: z.boolean().optional().describe('The personal items sold at a gain were entered under sales'),
  })).default([]).describe('One entry per Form 1099-K. No 1099-K does not mean no income: business sales still count.'),
  sa1099: z.array(zo({
    payer: z.string().optional(),
    isSpouse: z.boolean().optional().describe("Joint return: true if it is the spouse's 1099-SA"),
    box1: money.optional().describe('Box 1 gross distribution'), box2: money.optional().describe('Box 2 earnings on excess contributions'),
    code: z.enum(['1', '2', '3', '4', '5', '6']).optional().describe('Box 3 distribution code'),
    account: z.enum(['hsa', 'archer', 'ma']).optional().describe('Box 5 account type (default hsa)'),
  })).default([]).describe('One entry per Form 1099-SA (HSA payouts). The owner also needs an entry under hsa.'),
  hsa: z.array(zo({
    isSpouse: z.boolean().optional().describe("Joint return: true if it is the spouse's HSA"),
    contributions: money.optional().describe('Form 8889 line 2: what the filer (or anyone but the employer) put in for the year, including by the April deadline. NOT W-2 code W or pre-tax payroll money.'),
    monthsSelfOnly: z.number().int().min(0).max(12).optional().describe('Months eligible on the 1st with self-only HDHP coverage (no other health coverage, not on Medicare, not a dependent). Ask.'),
    monthsFamily: z.number().int().min(0).max(12).optional().describe('Months eligible on the 1st with family HDHP coverage. Ask.'),
    eligibleOnDecember1: z.boolean().optional(), familyOnDecember1: z.boolean().optional(),
    useLastMonthRule: z.boolean().optional().describe('Choose the last-month rule (testing period through next year). Ask; explain the 10% tax risk.'),
    age55OrOlder: z.boolean().optional().describe('55 or older at the end of the year'),
    spouseHasSeparateHsa: z.boolean().optional(), familyLimitShare: money.optional().describe('Line 6 share if the spouses agreed on other than half'),
    employerTimingIssue: z.boolean().optional().describe('W-2 code W includes another year\'s employer money (stops)'),
    excessWithdrawn: z.boolean().optional().describe('Contributions over the limit (and their earnings) taken out by the filing deadline'),
    testingPeriodFailure: z.boolean().optional().describe('Stopped being eligible during a testing period from an earlier year (stops)'),
    rolledOver: money.optional(), fundingDistribution: money.optional(), archerMsaContributions: money.optional(),
    qualifiedMedicalExpenses: money.optional().describe('Line 15: HSA payouts used for unreimbursed qualified medical expenses. These can\'t also go on Schedule A.'),
    exceptedAmount: money.optional().describe('Part of the taxable payouts made after age 65, disability or death (no 20% tax)'),
  })).default([]).describe('One entry per person with an HSA (Form 8889), combining all of that person\'s HSAs. Needed when there are contributions, W-2 code W, or a 1099-SA.'),
  iso: z.array(zo({
    shares: z.number().int().positive().describe('Form 3921 box 5: shares transferred'),
    exercisePrice: money.describe('Form 3921 box 3: exercise price per share'),
    fmvAtExercise: money.describe('Form 3921 box 4: fair market value per share on the exercise date'),
    soldSameYear: z.boolean().optional().describe('All of these shares were sold in the same calendar year as the exercise (no AMT adjustment). Ask.'),
    vestedAtExercise: z.boolean().optional().describe('The shares were vested and transferable at exercise (false = early exercise of unvested shares: stops). Ask.'),
  })).default([]).describe('Layer 14: one entry per incentive stock option exercise (Form 3921) this year. Feeds Form 6251 line 2i; the AMT is figured from it.'),
  students: z.array(zo({
    name: z.string().optional().describe('A first name or label (never written on a form)'),
    isDependent: z.boolean().optional().describe('The student is a dependent claimed on this return (not you or your spouse). Ask.'),
    tuitionPaid: money.optional().describe('Tuition and required enrollment fees actually PAID in the tax year (including books/supplies that must be paid to the school, and payments for a January-March term of next year). 1098-T box 1 is only a starting point. Never room and board, insurance, student health fees or transportation.'),
    courseMaterials: money.optional().describe('Books, supplies and equipment needed for a course, bought elsewhere (American opportunity credit only)'),
    taxFreeAssistance: money.optional().describe('Tax-free scholarships and grants (1098-T box 5 plus any not reported, including Pell), employer and veterans\' education aid; minus any part the student includes in income. Not loans, gifts or 529 payouts.'),
    refunds: money.optional().describe('Refunds of these expenses received in the year or before filing (including 1098-T box 10)'),
    paidWith529: money.optional().describe('Expenses already used to make a 529 or Coverdell ESA payout tax free, or deducted elsewhere'),
    received1098T: z.boolean().optional().describe('Got a Form 1098-T for the year (or an exception applies). false leaves the student out. Ask.'),
    idOk: z.boolean().optional().describe('2026: a dependent student has an SSN issued by the due date. 2025: the student has an SSN, ITIN or ATIN by the due date. Ask.'),
    aotcClaimed4Years: z.boolean().optional().describe('Form 8863 line 23: the American opportunity (or Hope) credit was already claimed for 4 earlier years. Ask.'),
    halfTimeDegree: z.boolean().optional().describe('Line 24: at least half-time in a degree or credential program for one academic period starting in the year (1098-T box 8 suggests it). Ask.'),
    firstFourYearsDone: z.boolean().optional().describe('Line 25: finished the first 4 years of college before the year (1098-T box 9 graduate suggests yes). Ask.'),
    felonyDrug: z.boolean().optional().describe('Line 26: felony drug conviction by year end. Ask.'),
  })).default([]).describe('Layer 15: one entry per student for the education credits (Form 8863). The American opportunity credit is used when a student qualifies; otherwise the lifetime learning credit.'),
  businesses: z.array(zo({
    name: z.string().optional(),
    isSpouse: z.boolean().optional().describe("Joint return: true if it is the spouse's business (Schedule SE is per person)"),
    forProfit: z.boolean().optional().describe('Run regularly to make a profit, not a hobby. Ask.'),
    specialCases: z.boolean().optional().describe('Statutory employee, partnership or joint venture with spouse, community property, Form 8829 home office or not all income from the home office, DOT 80% meals, prior passive losses, 1099-K for personal items. Ask; true stops.'),
    materiallyParticipated: z.boolean().optional().describe('Line G. Asked when there is a loss, and (2026) when the $400 QBI minimum could apply.'),
    qbiOtherAdjustments: money.optional().describe('QBI: the part of the self-employed health insurance deduction and SEP, SIMPLE or solo 401(k) contributions (Schedule 1 lines 16-17) from this business. Asked only with other adjustments.'),
    allAtRisk: z.boolean().optional().describe('Line 32a. Asked only when there is a loss.'),
    grossReceipts: money.optional().describe('Line 1: ALL business receipts, with or without a 1099 (include every 1099-NEC box 1a and 1099-K for this business)'),
    returns: money.optional().describe('Line 2 returns and allowances'), costOfGoodsSold: money.optional().describe('Line 4 (Part III line 42)'),
    otherIncome: money.optional().describe('Line 6 other business income'),
    carActual: money.optional().describe('Line 9 actual car costs (business share). Use this OR the miles, not both.'),
    milesJanJun: money.optional().describe('Business miles Jan 1 to Jun 30, 2026 (72.5 cents/mile)'),
    milesJulDec: money.optional().describe('Business miles Jul 1 to Dec 31, 2026 (76 cents/mile)'),
    parkingTolls: money.optional().describe('Business parking and tolls (added to line 9)'),
    mealsPaid: money.optional().describe('FULL cost of business meals; line 24b takes 50%'),
    homeOfficeSqFt: money.optional().describe('Simplified home office: square feet used regularly and only for business ($5/sq ft, max 300)'),
    ...Object.fromEntries(Object.entries(SC_EXPENSES).map(([k, l]) => [k, money.optional().describe(`Schedule C line ${l}`)])),
  })).default([]).describe('One entry per Schedule C business or side job, including ones with no 1099.'),
  form8606: zo(Object.fromEntries(['you', 'spouse'].map(who => [who, zo({
    nondeductibleContributions: money.optional().describe('Line 1: after-tax traditional IRA contributions for 2026 (a backdoor Roth starts here)'),
    priorBasis: money.optional().describe('Line 2: basis from earlier years, usually line 14 of the last Form 8606 filed'),
    contributionsMadeNextYear: money.optional().describe('Line 4: part of line 1 contributed Jan 1 to Apr 15, 2027'),
    yearEndValue: money.optional().describe('Line 6: Dec 31, 2026 value of ALL traditional, SEP and SIMPLE IRAs of this person, plus outstanding rollovers. The pro-rata rule uses it.'),
    rothContributionBasis: money.optional().describe('Line 22 (Roth payouts): regular Roth IRA contributions not yet taken out, including this year\'s. tax_ira_basis mode "start" gives it'),
    rothConversionBasisPrior: money.optional().describe('Roth payouts: conversions and plan rollovers to Roth IRAs from earlier years not yet taken out (line 24 adds this year\'s). tax_ira_basis gives it'),
    planRothTaxable: money.optional().describe('This year\'s rollover from a 401(k) or other plan to a Roth IRA: the taxed part'),
    planRothNontaxable: money.optional().describe('This year\'s rollover from a plan to a Roth IRA: the part that was not taxed'),
    hadRecentConversions: z.boolean().optional().describe('Early Roth payout (code J): any conversion or plan rollover to a Roth IRA in the last four years? tax_ira_basis gives it'),
    recentConversions: z.record(zo({ taxable: money.optional(), nontaxable: money.optional() })).optional().describe('Early Roth payout: each of the last four years\' conversions and plan rollovers to Roth IRAs, keyed by year ("2022": {taxable, nontaxable}); taxed part = Form 8606 line 18, untaxed = line 17. tax_ira_basis gives it'),
  }).optional()]))).optional().describe('Form 8606 numbers that no 1099-R shows, per person: Part I when answers.iraBasisOrConversion is true, Part III (the Roth basis) for any Roth IRA payout. Build these with tax_ira_basis from last year\'s record.'),
  amtCredit: zo({
    priorFilingStatus: z.enum(['single', 'mfj', 'mfs', 'hoh', 'qss']).optional().describe("LAST year's filing status (defaults to this year's)"),
    prior6251Line1: money.optional().describe("Last year's Form 6251 line 1b (line 1 on the 2024 form)"),
    ...Object.fromEntries(['2a', '2b', '2c', '2d', '2e', '2g', '2h'].map(l => [`prior6251Line${l}`, money.optional().describe(`Last year's Form 6251 line ${l}`)])),
    prior6251Line10: money.optional().describe("Last year's Form 6251 line 10 (regular tax less foreign tax credit)"),
    prior6251Line11: money.optional().describe("Last year's Form 6251 line 11 (AMT paid)"),
    priorForeignTaxCredit: money.optional().describe("Last year's Schedule 3 line 1, only if claimed without Form 1116"),
    priorCarryforward: money.optional().describe("Last year's Form 8801 line 26"),
    priorQdcgtLine4: money.optional().describe("Last year's Qualified Dividends and Capital Gain Tax Worksheet line 4 (0 if not used)"),
    priorQdcgtLine5: money.optional().describe('Last year\'s QDCGT worksheet line 5'),
    priorScheduleDLine19: money.optional().describe("Last year's Schedule D line 19 (unrecaptured section 1250 gain; more than 0 stops)"),
    specialCases: z.boolean().optional().describe('Last year: net operating loss, estate/trust K-1 AMT items, Form 2555, Form 1116 AMT foreign tax credit, AMT capital gains that differed (ISO shares sold), unallowed EV credit, or the Schedule D Tax Worksheet. true stops.'),
  }).optional().describe('Form 8801 (credit for AMT paid in an earlier year, often from ISO exercises): last year\'s numbers. Give it when last year\'s return had AMT or a Form 8801 carryforward.'),
  form5329: zo(Object.fromEntries(['you', 'spouse'].map(who => [who, zo({
    traditionalContributions: money.optional().describe('Traditional IRA contributions for the year (including ones made by the April deadline; not rollovers or employer SEP/SIMPLE money)'),
    rothContributions: money.optional().describe('Roth IRA contributions for the year (not conversions or rollovers)'),
    traditionalExcessWithdrawn: money.optional().describe('This year\'s excess traditional contributions taken out with earnings by the due date'),
    rothExcessWithdrawn: money.optional().describe('This year\'s excess Roth contributions taken out with earnings by the due date'),
    priorTraditionalExcess: money.optional().describe("Last year's Form 5329 line 16 (only if last year's line 17 was more than 0)"),
    traditionalDistributions: money.optional().describe('Traditional IRA payouts included in income this year (line 11)'),
    priorExcessReturned: money.optional().describe('Line 12: earlier excess contributions returned this year'),
    priorRothExcess: money.optional().describe("Last year's Form 5329 line 24 (only if last year's line 25 was more than 0)"),
    priorHsaExcess: money.optional().describe("Last year's Form 5329 line 48 (only if last year's line 49 was more than 0)"),
    rmdRequired: money.optional().describe('Required minimum distribution for the year (all plans that owed one)'),
    rmdTaken: money.optional().describe('Amount taken toward it by the deadline'),
    rothDistributionsTyped: money.optional().describe('Line 20 override: Roth payouts (blank uses Form 8606 line 19)'),
    age50: z.boolean().optional().describe('50 or older at the end of the year. Ask.'),
    taxableCompensation: money.optional().describe('Taxable compensation for the IRA limit (wages, net SE earnings, taxable alimony; not investment income or pensions)'),
    traditionalValue: money.optional().describe('Dec 31 value of all traditional IRAs (asked only with an excess)'),
    rothValue: money.optional().describe('Dec 31 value of all Roth IRAs (asked only with an excess)'),
    hsaValue: money.optional().describe('Dec 31 value of all HSAs (asked only with an excess)'),
    rmdCorrected: z.boolean().optional().describe('Missed RMD: the shortfall was (or will be) taken from the same plan in the correction window. Ask.'),
    rmdWaiver: z.boolean().optional().describe('Missed RMD: asking the IRS to waive the tax (true stops)'),
  }).optional()]))).optional().describe('Form 5329 numbers per person: IRA and Roth contributions (excess-contribution check), prior-year excesses, required minimum distributions. Exceptions to the 10% tax go on each 1099-R.'),
  rentals: z.array(zo({
    name: z.string().optional().describe('A label for the property (the address is never stored)'),
    propertyType: z.enum(['single_family', 'multi_family', 'vacation_short_term', 'commercial', 'land', 'royalties', 'self_rental', 'other']).describe('Schedule E line 1b'),
    fairRentalDays: z.number().int().min(0).max(366).optional().describe('Line 2: days rented at a fair price'),
    personalUseDays: z.number().int().min(0).max(366).optional().describe('Line 2: days of personal use (you, family, anyone paying below fair rent)'),
    rents: money.optional().describe('Line 3 rents received (include 1099-MISC box 1 and 1099-K rents)'),
    royalties: money.optional().describe('Line 4 royalties received (1099-MISC box 2)'),
    ...Object.fromEntries([['advertising', '5'], ['autoTravel', '6'], ['cleaningMaintenance', '7'], ['commissions', '8'], ['insurance', '9'], ['legalProfessional', '10'], ['managementFees', '11'],
      ['mortgageInterest', '12'], ['vehicleLoanInterest', '13a'], ['otherInterest', '13b'], ['repairs', '14'], ['supplies', '15'], ['taxes', '16'], ['utilities', '17'],
      ['depreciation', '18'], ['otherExpenses', '19']].map(([k, l]) => [k, money.optional().describe(`Schedule E line ${l}`)])),
    priorUnallowedLoss: money.optional().describe("This property's prior-year unallowed passive loss (last year's Form 8582 Part VII column (c))"),
    expensesAreRentalShare: z.boolean().optional().describe('With personal use days: the expenses entered are already only the rental share. Ask.'),
    averageStayShort: z.boolean().optional().describe('Vacation/short-term: average guest stay 7 days or less (or 30 with significant services). true stops. Ask.'),
    activelyParticipated: z.boolean().optional().describe('With a loss: own 10%+ and make management decisions. Ask.'),
    allAtRisk: z.boolean().optional().describe('With a loss: no nonrecourse financing. Ask.'),
  })).default([]).describe('Schedule E Part I: one entry per rental property or royalty source (Form 8582 limits rental losses).'),
  socialSecurity: z.array(zo({
    form: z.enum(['ssa', 'rrb']).optional().describe('ssa = Form SSA-1099; rrb = Form RRB-1099 (railroad tier 1, social security equivalent)'),
    box3: money.optional().describe('Box 3 benefits paid'), box4: money.optional().describe('Box 4 benefits repaid'),
    box5: money.optional().describe('Box 5 net benefits; negative (in parentheses on the form) when repayments are larger'),
    box6: money.optional().describe('SSA-1099 box 6 voluntary federal income tax withheld'),
    box10: money.optional().describe('RRB-1099 box 10 federal income tax withheld'),
  })).default([]).describe("One entry per SSA-1099 or RRB-1099, both spouses on a joint return. A child's benefits belong on the child's return."),
  interest: z.array(zo({ payer: z.string().optional(), ...intBox })).default([]).describe('One entry per Form 1099-INT. Leave blank boxes out.'),
  dividends: z.array(zo({
    payer: z.string().optional(), ...divBox,
    holdingPeriodMet: z.boolean().optional().describe('Filer confirms every share was held long enough for box 1b to be qualified. Ask the filer; never assume.'),
    nonQualifyingPortionOf1b: money.optional().describe('Only if holdingPeriodMet is false: the part of box 1b that fails the holding period.'),
    box3ExceedsBasis: z.boolean().optional().describe('Only if box 3 has an amount: have return-of-capital payments exceeded the cost of the shares?'),
    box5HeldOver45Days: z.boolean().optional().describe('Only if box 5 has an amount: were the shares held more than 45 days? Decides Form 8995 line 6. Ask the filer; never assume.'),
  })).default([]).describe('One entry per Form 1099-DIV. Leave blank boxes out.'),
  sales: z.array(zo({
    description: z.string().optional(),
    form: z.enum(['1099b', '1099da', 'noneSecurity', 'noneDigital']).describe('Which form reported the sale. noneSecurity / noneDigital = no 1099 (stock or fund / digital asset).'),
    term: z.enum(['short', 'long']).optional().describe('1099-B box 2 / 1099-DA box 6. If the form leaves it blank, ask the filer for the purchase and sale dates; held more than 1 year = long.'),
    proceeds: money.optional().describe('1099-B box 1d / 1099-DA box 1f'),
    basis: money.optional().describe('1099-B box 1e / 1099-DA box 1g. Leave out if the box is blank. A printed 0 is 0, not blank.'),
    basisReportedToIrs: z.boolean().optional().describe('1099-B box 12 / 1099-DA box 2 checked'),
    washSale: money.optional().describe('1099-B box 1g / 1099-DA box 1i'),
    washSaleFound: money.optional().describe('Wash sale loss NOT in box 1g: found across accounts, a spouse\'s account or an IRA (from tax_check_sales)'),
    washBasisAdded: money.optional().describe('Disallowed loss from an earlier wash sale that belongs in these shares\' basis but is not in the basis entered (from tax_check_sales)'),
    marketDiscount: money.optional().describe('1099-B box 1f / 1099-DA box 1h'),
    withholding: money.optional().describe('Box 4'),
    ordinaryBox: z.boolean().optional().describe('"Ordinary" checked in 1099-B box 2 / 1099-DA box 6'),
    collectiblesOrQofBox: z.boolean().optional().describe('1099-B box 3 / 1099-DA box 3b checked, or a collectible sold with no form'),
    lossNotAllowedBox: z.boolean().optional().describe('1099-B box 7 / 1099-DA box 5 checked'),
    isEmployerStock: z.boolean().optional().describe('Filer says the shares came from an RSU, stock option or ESPP. Ask; never assume.'),
    correctBasis: money.optional().describe('Employer stock only: cost plus income already on the W-2, from the supplemental statement or plan records'),
    ownBasis: money.optional().describe('Only when the form shows no basis: what the filer paid, from their records'),
  })).default([]).describe('One entry per sale (each row of a 1099-B or 1099-DA, or a sale with no form).'),
  dependents: z.array(zo({
    name: z.string().optional().describe('A first name or label so the filer can tell people apart. Never written on a form.'),
    relationship: z.enum(['child', 'grandchild', 'sibling', 'niece_nephew', 'parent', 'other_relative', 'household_member']).optional()
      .describe('child = son, daughter, stepchild, adopted or eligible foster child; grandchild = any descendant of your child; sibling = brother, sister, half or step sibling; niece_nephew = descendant of a sibling; parent = parent, grandparent or stepparent; other_relative = aunt, uncle or in-law; household_member = not related, lived with you all year'),
    age: z.number().int().min(0).max(125).optional().describe('Age at the end of the tax year'),
    taxId: z.enum(['ssn', 'ssn_not_valid_for_work', 'itin', 'atin', 'none']).optional().describe('"ssn" only if the card allows work (no "Not valid for employment") and was issued by the return due date. Ask.'),
    livedWithYouOverHalfYear: z.boolean().optional().describe('Lived with the filer more than half the year (temporary absences count as living there). Ask.'),
    livedInUsOverHalfYear: z.boolean().optional().describe('For the EIC: the home shared with this person was in the U.S. more than half the year'),
    youngerThanYou: z.boolean().optional().describe('Siblings and nieces/nephews: younger than the filer (or spouse)'),
    student: z.boolean().optional().describe('Full-time student during some part of 5 calendar months (asked for ages 19-23)'),
    disabled: z.boolean().optional().describe('Permanently and totally disabled. Ask; never assume.'),
    providedOverHalfOwnSupport: z.boolean().optional(),
    filesJointReturn: z.boolean().optional().describe('Filing a joint return for the year (other than only to claim a refund)'),
    citizenOrResident: z.boolean().optional().describe('U.S. citizen, U.S. national or U.S. resident alien'),
    otherCanClaimAsQualifyingChild: z.boolean().optional().describe('Could another person (other parent, grandparent in the home) also claim this child, or did a parent release the claim on Form 8332? true stops the tool: tie-breaker rules are not encoded.'),
    livedWithYouAllYear: z.boolean().optional().describe('Household members only'),
    qualifyingChildOfAnother: z.boolean().optional().describe('Qualifying relative test: is this person the qualifying child of any other taxpayer?'),
    grossIncome: money.optional().describe('Qualifying relative test: this person\'s gross income for the year'),
    youProvidedOverHalfSupport: z.boolean().optional().describe('Qualifying relative test: the filer provided over half of this person\'s total support'),
    careExpenses: money.optional().describe('Paid during the year for this person\'s care so the filer (and spouse) could work or look for work (Form 2441)'),
  })).default([]).describe('People the filer might claim: children, relatives, household members. Only pass what the filer said; the tool asks the rest and decides who is a dependent, who counts for the child tax credit, the EIC and the child care credit.'),
  mortgages: z.array(zo({
    lender: z.string().optional(),
    box1: money.optional().describe('Form 1098 box 1 mortgage interest'),
    box2: money.optional().describe('Box 2 outstanding principal'),
    box4: money.optional().describe('Box 4 refund of overpaid interest'),
    box5: money.optional().describe('Box 5 mortgage insurance premiums'),
    box6: money.optional().describe('Box 6 points'),
  })).default([]).describe('One entry per Form 1098.'),
  gambling: zo({
    winnings: money.optional().describe('Total gambling winnings for the year, in full (W-2G box 1, sportsbook and casino wins, lotteries, fantasy sports). Prediction-market contracts only if the filer chose the gambling reading. Never subtract losses.'),
    losses: money.optional().describe('Total gambling losses for the year (positive number). Deductible only if itemizing; from 2026 only 90% count.'),
  }).optional().describe('Gambling winnings (Schedule 1 line 8b) and losses (Schedule A).'),
  form6781: zo({
    netGain: money.optional().describe('Form 6781 line 7: net gain or (loss) on section 1256 contracts, including open contracts at year-end value. Negative for a loss.'),
  }).optional().describe('Section 1256 contracts (futures, nonequity options). Split 40% short-term / 60% long-term onto Schedule D lines 4 and 11.'),
  deductions: zo({
    adjustedGrossIncome: money.optional().describe('Form 1040 line 11a. Give it only when the filer has income or adjustments this tool does not add up (answers.hasOtherIncomeOrAdjustments true). Otherwise the tool adds it up and flags a typed value that disagrees.'),
    canBeClaimedAsDependent: z.boolean().optional(),
    spouseItemizes: z.boolean().optional().describe('Married filing separately only'),
    agedBlindBoxes: z.number().int().min(0).max(4).optional().describe('Count of: born before Jan 2 1962; blind; spouse born before Jan 2 1962; spouse blind (2025: Jan 2 1961). Left blank, it counts the age boxes the youBornBefore/spouseBornBefore answers imply; type it when anyone is blind'),
    medicalExpenses: money.optional().describe('Unreimbursed medical and dental expenses'),
    stateLocalIncomeOrSalesTax: money.optional().describe('State and local income taxes paid in 2026 (or general sales taxes instead, not both). Leave out to use the W-2 boxes 17 and 19 total.'),
    realEstateTax: money.optional(),
    personalPropertyTax: money.optional(),
    mortgageInterestNotOn1098: money.optional(),
    pointsNotOn1098: money.optional(),
    investmentInterest: money.optional(),
    cashGifts: money.optional().describe('Charitable gifts by cash or check'),
    noncashGifts: money.optional().describe('Charitable gifts of property, at fair market value'),
    charityCarryover: money.optional(),
    mortgageSpecialSituations: z.boolean().optional(),
    hasExcludedForeignIncome: z.boolean().optional(),
    giftsOfAppreciatedProperty: z.boolean().optional(),
    hasOtherItemizedDeductions: z.boolean().optional(),
    form1040Line13b: money.optional().describe('Form 1040 line 13b, the QBI deduction, typed only when the tool asks: above the Form 8995 threshold or with K-1/PTP/cooperative amounts (Form 8995-A). Otherwise the tool figures Form 8995 itself and ignores this.'),
    qbiDeduction: money.optional().describe('Same as form1040Line13b under a name that fits both years: on the 2025 Form 1040 the QBI deduction is line 13a.'),
    cashGiftsEligibleForLine12f: money.optional().describe('Cash gifts made directly to qualifying charities (not donor-advised funds or 509(a)(3) organizations)'),
    studentLoanInterestPaid: money.optional().describe('Student loan interest actually paid in the year (Form 1098-E box 1 is the starting point; add loans with no 1098-E). Schedule 1 line 21, at most $2,500, phased out by MAGI.'),
    studentLoanPaidFrom529Earnings: money.optional().describe('Part of that interest paid with tax-free 529 plan earnings (not deductible)'),
  }).default({}).describe('Standard vs. itemized deductions. Only pass what the filer told you; the tool asks for the rest.'),
  answers: zo({
    hasForeignAccountOrTrust: z.boolean().optional(),
    hasOtherScheduleDItems: z.boolean().optional().describe('K-1 capital gains, Forms 4797/2439/6252/4684/6781/8824, or a section 1202 exclusion'),
    hasCapitalLossCarryover: z.boolean().optional().describe('A capital loss carries over from 2025'),
    prior2025Line15: money.optional().describe('2025 Form 1040 line 15; negative if it would have been below zero'),
    prior2025SchedDLine21: money.optional().describe('2025 Schedule D line 21, as a negative number'),
    prior2025SchedDLine7: money.optional().describe('2025 Schedule D line 7, negative if a loss'),
    prior2025SchedDLine15: money.optional().describe('2025 Schedule D line 15, negative if a loss'),
    priorYearLine15: money.optional().describe('Year-neutral name for the prior year\'s Form 1040 line 15 (for a 2025 return: the 2024 line 15)'),
    priorYearSchedDLine21: money.optional().describe('Prior year Schedule D line 21, as a negative number'),
    priorYearSchedDLine7: money.optional().describe('Prior year Schedule D line 7'),
    priorYearSchedDLine15: money.optional().describe('Prior year Schedule D line 15'),
    anyEmployerStockSales: z.boolean().optional(),
    hasUnreportedWashSale: z.boolean().optional(),
    hasOutOfScopeInterestItems: z.boolean().optional(),
    claimsSavingsBondEducationExclusion: z.boolean().optional(),
    foreignTaxOtherConditionsConfirmed: z.boolean().optional(),
    hasOtherIncomeOrAdjustments: z.boolean().optional().describe('Any income or adjustments besides the W-2s, 1099s and SSA-1099s given here (unemployment, business, rental, K-1, IRA/HSA/student-loan deductions...). Ask; never assume false.'),
    iraBasisOrConversion: z.boolean().optional().describe('Ever made nondeductible traditional IRA contributions, or converted to a Roth in 2026? Ask; never assume.'),
    iraSpecialCases: z.boolean().optional().describe('Recharacterized or returned IRA contribution, a Roth payout used for a first home or as a qualified disaster payout, or a disaster/birth/adoption repayment in or for 2026? These stop the tool.'),
    deferralsOverLimitAreCatchUp: z.boolean().optional().describe('Only when asked: is every dollar of 401(k)/403(b) deferrals over $24,500 an allowed age-50 catch-up?'),
    ssLivedApartAllYear: z.boolean().optional().describe('Married filing separately with benefits: lived apart from the spouse all year?'),
    ssWorksheetExceptions: z.boolean().optional().describe('With benefits: traditional IRA contribution while covered by a workplace plan, Form 2555/4563/8815, adoption or Puerto Rico exclusion, or terrorist-attack disability pay? Ask; never assume.'),
    ssLumpSumForEarlierYear: z.boolean().optional().describe('With benefits: does the form show a lump-sum (back) payment for an earlier year?'),
    form1040Line8: money.optional().describe('Only with benefits and other income: Schedule 1 line 10 additional income'),
    ssOtherAdjustments: money.optional().describe('Only with benefits and other income: Schedule 1 lines 11-20, 23 and 25, not counting the 1099-INT box 2 penalty'),
    youBornBefore1962: z.boolean().optional().describe('2026: filer born before January 2, 1962 (senior deduction). Ask.'),
    spouseBornBefore1962: z.boolean().optional().describe('2026: joint return, spouse born before January 2, 1962. Ask.'),
    youBornBefore1961: z.boolean().optional().describe('2025: filer born before January 2, 1961 (senior deduction). Ask.'),
    spouseBornBefore1961: z.boolean().optional().describe('2025: joint return, spouse born before January 2, 1961. Ask.'),
    schedule1AValidSsn: z.boolean().optional().describe('Each person claiming tips, overtime or the senior deduction has an SSN valid for work (not an ITIN)'),
    tipsQualify: z.boolean().optional().describe('All W-2 box 12 TP tips were earned in an IRS-listed tipped occupation and paid voluntarily (not service charges)'),
    schedule1AOtherItems: z.boolean().optional().describe('With other income: tips or overtime on 1099-NEC/MISC/K or Form 4137, or excluded Puerto Rico income, Form 2555 or 4563'),
    taxableIncome: money.optional().describe('Form 1040 line 15. Optional: the tool figures it; a typed value that disagrees is flagged.'),
    otherIncomeIncludesEarnedIncome: z.boolean().optional().describe('With other income: does it include earned income (tips not on a W-2, household wages without a W-2, Medicaid waiver payments, disability pension before minimum retirement age)? true stops the family credits.'),
    hohConsideredUnmarried: z.boolean().optional().describe('Head of household only: unmarried, or considered unmarried, at year end (see the question text). Ask; false stops.'),
    hohHomeAndQualifyingPerson: z.boolean().optional().describe('Head of household only: paid over half the cost of a home shared over half the year with a qualifying person (or a dependent parent\'s home all year). Ask; false stops.'),
    qssSpouseDiedInTime: z.boolean().optional().describe('Qualifying surviving spouse only: spouse died in one of the two prior years and no remarriage. Ask; false stops.'),
    qssOtherConditions: z.boolean().optional().describe('Qualifying surviving spouse only: dependent child or stepchild lived in the home all year, paid over half its cost, could have filed jointly the year the spouse died. Ask; false stops.'),
    owesScheduleTwoPartOne: z.boolean().optional().describe('Must repay excess advance premium tax credit (Form 8962) or owes another Schedule 2 line 1 amount. AMT is figured, not asked. Asked when credits apply; true stops.'),
    hasOtherNonrefundableCredits: z.boolean().optional().describe('Claims another nonrefundable credit (education, saver\'s, energy, adoption, mortgage interest certificate, elderly or disabled). true stops.'),
    ctcFilerSsn: z.boolean().optional().describe('The filer (or one spouse on a joint return) has an SSN valid for work issued by the due date; the other has an SSN or ITIN'),
    eicFilerConditions: z.boolean().optional().describe('EIC: filer (and spouse) have SSNs valid for work, were U.S. citizens or resident aliens all year, and are not filing Form 2555'),
    eicQualifyingChildOfAnother: z.boolean().optional().describe('EIC: could the filer (or spouse) be the qualifying child of another taxpayer?'),
    eicChildlessAgeHome: z.boolean().optional().describe('EIC with no qualifying child: filer or spouse age 25-64 at year end and main home in the U.S. over half the year'),
    publicBenefitEligible: z.boolean().optional().describe('2026 only (Schedule 3-A): filer or spouse is a U.S. citizen, national or qualified alien, needed for the refundable EIC and ACTC'),
    careProviderQualifies: z.boolean().optional().describe('Form 2441: every provider is not the spouse, the child\'s parent, a dependent, or the filer\'s child under 19, and the filer has each provider\'s name, address and TIN'),
    spouseStudentOrDisabled: z.boolean().optional().describe('Form 2441, joint return: either spouse a full-time student or disabled (deemed income is not encoded: true stops)'),
    priorYearCareExpenses: z.boolean().optional().describe('Form 2441: paid prior-year care expenses this year (line 9b; true stops)'),
    dependentCareBenefitSpecialCases: z.boolean().optional().describe('W-2 box 10: carryover or grace-period amount, forfeited amount, plan limit below the exclusion, or benefits from own business (true stops)'),
    qbiOtherSources: z.boolean().optional().describe('QBI: any K-1 (partnership, S corp, estate, trust), PTP income, rental or farm run as a business, 1099-PATR cooperative payments, aggregated businesses, or a released prior-year business loss? true means line 13b is typed (Form 8995-A).'),
    qbiHasCarryforward: z.boolean().optional().describe("QBI: did last year's Form 8995 show a loss carryforward (line 16 or 17; Form 8995-A lines 39-40)?"),
    qbiLossCarryforward: money.optional().describe("Last year's Form 8995 line 16 (or 8995-A line 39) as a positive number"),
    qbiReitLossCarryforward: money.optional().describe("Last year's Form 8995 line 17 (or 8995-A line 40) as a positive number"),
    niitOtherItems: z.boolean().optional().describe('Asked when AGI is over the NIIT threshold: rental/royalty/K-1 income, a trading or passive business, sale of business property or a partnership interest, NUA, business interest, ESOP or Alaska PFD dividends, CFC/PFIC, nonresident spouse. true stops.'),
    educationSpecialCases: z.boolean().optional().describe('Asked when there is a student or student loan interest: nonresident alien part of the year, Form 2555/4563 or Puerto Rico exclusion, 1098-T box 4 or 6 amounts, recapture of an earlier credit, AOTC denied after 2015 (Form 8862). true stops.'),
    educationFilerIdOk: z.boolean().optional().describe('2026: you (or one spouse on a joint return) have an SSN valid for work by the due date (needed for either education credit). 2025: you have an SSN, ITIN or ATIN by the due date (American opportunity credit only). Ask.'),
    aotcRefundNotAllowed: z.boolean().optional().describe('Form 8863 line 7 box: under 24 at year end with the age/student/support tests met, a parent alive, not filing jointly. true makes the credit nonrefundable. Ask.'),
    studentLoanQualifies: z.boolean().optional().describe('Every loan is a qualified student loan (only for higher education costs of you, your spouse or a dependent; not from a relative or employer plan) AND nobody can claim you or your spouse as a dependent. false means no deduction. Ask.'),
    form5329OtherParts: z.boolean().optional().describe('Asked with Form 5329: Coverdell/529/ABLE payouts in income, Coverdell/Archer/ABLE/Trump account excess, or a deductible traditional IRA contribution. true stops.'),
    mfsLivedWithSpouse: z.boolean().optional().describe('Married filing separately: lived with the spouse at any time in the year (Roth limit, rental allowance). Ask.'),
    rentalSpecialCases: z.boolean().optional().describe('With rentals: real estate professional, rental QBI as a business, a rental sold this year, a rental partnership, or other passive activities. true stops.'),
    rentalModifiedAgi: money.optional().describe('Form 8582 line 6 modified AGI, typed only when asked (rental loss and other income)'),
    amtOtherItems: z.boolean().optional().describe('Asked when Form 6251 line 6 is over zero and the filer has other income, sales, a business, itemized deductions or ISOs: any Form 6251 item beyond taxes, the standard deduction, private activity bond interest and ISO exercises (for example selling ISO shares exercised in an earlier year). true stops.'),
  }).default({}).describe('The filer\'s own answers. Only pass what the filer actually told you; leave the rest out and the tool will ask.'),
  sources: z.array(zo({ where: z.string(), how: z.string(), file: z.string().optional(), session: z.string().optional(), seal: z.string().optional() })).optional()
    .describe('Pass back exactly the `sources` list tax_import_forms returned (renumber `where` only if you reorder items). It records which items came from an issuer\'s file and lets the filler detect numbers changed after import. Leave out for typed-in items; never invent entries.'),
  confirmedUnusual: z.array(z.string()).optional().describe('Ids from input_checks.unusual that the FILER confirmed against their paper form. Never confirm on their behalf.'),
}

const HOW_TO_USE = `Use this result as the source of truth. Do not do tax arithmetic yourself.
- If "questions" is not empty, ask the filer those questions in plain words, then call again. Do not guess answers.
- If "stops" is not empty, tell the filer this situation is outside what this tool has encoded and tested, give the reason, and suggest IRS Free File, VITA, or a paid preparer for that part.
- A line with value null is not known yet. Say so; never fill it in.
- complete: false means the return is not done: read not_complete_because to the filer. A flag marked blocking means a number is missing or wrong; never call the return finished while one is on.
- When you state a line, cite the rule id and quote shown in "citations".`

// The first answer in each session carries the full privacy notice, later ones a one-line reminder.
let privacyShown = false
const withPrivacy = obj => {
  const first = !privacyShown; privacyShown = true
  const p = first ? { privacy_notice: PRIVACY_NOTICE, privacy_how_to_use: 'Tell the filer the headline and the settings for the app they are using, in plain words, before going further. Do this once.' } : { privacy: PRIVACY_SHORT }
  return typeof obj === 'string' ? `${obj}\n\n${first ? JSON.stringify(p, null, 1) : PRIVACY_SHORT}` : { ...p, ...obj }
}
// Every answer says when the rules are out of date (the tool can't check online; see mcp/freshness.mjs).
const withFreshness = obj => { const f = freshness(); if (!f) return obj; return typeof obj === 'string' ? `${obj}\n\nRULES MAY BE OUT OF DATE: ${f.warning}` : { rules_out_of_date: f, ...obj } }
const text = obj => ({ content: [{ type: 'text', text: (o => typeof o === 'string' ? o : JSON.stringify(o, null, 1))(withFreshness(withPrivacy(obj))) }] })
// A JSON parser's message quotes the start of the text it failed on, which could be a pasted SSN or name; never pass it on.
const safeMessage = m => /not valid JSON|Unexpected token|Unexpected end of JSON/i.test(String(m)) ? 'A file or value was not valid JSON (the parser message is not shown because it quotes the contents).' : m
const guard = fn => async args => { try { return await fn(args) } catch (e) { return { isError: true, ...text(`Input error: ${safeMessage(e.message)}`) } } }

const Y2025_NOTES = ['Same layers as 2026, built from the final 2025 forms: pass taxYear: 2025 to tax1099_prepare, tax1099_check_answer, tax1099_box_rule, tax1099_get_rule and tax1099_coverage.',
  '2025 differences handled: standard deduction $15,750 / $31,500 / $23,625; SALT cap $40,000 phasing down above $500,000; no mortgage insurance deduction, 0.5% charity floor, 5.4% itemized trim or line 12f; tips from W-2 box 7 (or qualifiedTips) and overtime typed from pay records (no box 12 TP/TT); senior deduction for those born before January 2, 1961; 70 cents a mile; social security wage base $176,100; Additional Medicare Tax all on Schedule 2 line 11; 10% early payout tax on Schedule 2 line 8; Form 1040 line 13a is QBI and 13b is Schedule 1-A.',
  'Line names in results keep the 2026 internal names (e.g. /form1040Line13b) but every label shows the 2025 form line (e.g. "Form 1040 line 13a").']
const Y2025_TESTS = ['314 of 314 quotes verified verbatim in final 2025 documents', 'Every 2025 amount matched in two sources', '16,496 of 16,496 2025 Tax Table lookups',
  'Random households vs. independent references (2025 amounts): 3,000 (tax), 1,691 (sales and Schedule D), 2,000 each for deductions, W-2s, 1099-R, Social Security, Schedule 1-A, Form 8606, self-employment',
  '24 worked 2025 scenarios aimed at 2025-vs-2026 mix-ups, gambling and section 1256', 'Planted-mistake test not yet run on the 2025 build']
const server = new McpServer({ name: 'tax-1099-fact-graph', version: TOOL.version }, { instructions: `NOT TAX ADVICE. These tools check arithmetic and cite IRS sources; they do not replace a tax professional, and the IRS does not endorse them. The filer is responsible for the return they sign. Tell the filer this once, near the start, along with the privacy notice in your first tool result: the engine is local, but what they type goes to the AI company under their account's training and retention settings (tax_privacy has the details). Never ask for or repeat SSNs, names, addresses or account numbers, and don't open tax PDFs yourself: use the import tools, which read files locally and return amounts only. For names, SSNs, address and bank details on the forms, use tax_add_identity: the filer types them on a private page on their own computer and you never see them. Tax year 2026 rules (and the same rules for 2025: pass taxYear: 2025) for Form W-2 (wages, excess social security, Additional Medicare Tax, AGI), Schedule 1-A (tips, overtime, new-car loan interest, the senior deduction), Form 1099-R (IRAs, pensions, rollovers, QCDs, early-payout tax), Form 8606 (IRA basis, the pro-rata rule, Roth conversions and backdoor Roths, Roth IRA payouts with the Form 5329 recapture amount; tax_ira_basis keeps the basis record year to year), the underpayment penalty and next year's estimated payments (tax_estimated_tax: Forms 2210 and 1040-ES), Form 1099-NEC with Schedule C, Schedule SE and Form 8959 Part IV (self-employment income and tax), Forms SSA-1099 and RRB-1099 (taxable Social Security benefits), Forms 1099-INT, 1099-DIV, 1099-B and 1099-DA (with Form 8949 and Schedule D), Form 1098, the standard vs. itemized deduction (Schedule A), Form 1099-MISC, Form 1099-K (split into business, personal and mistaken amounts), HSAs (Form 8889 and Form 1099-SA), dependents and the family credits (Schedule 8812 child tax credit, credit for other dependents and additional child tax credit; the earned income credit from the EIC Table; Form 2441 child and dependent care credit and W-2 box 10 benefits), gambling winnings and losses, Form 6781 section 1256 contracts, prediction-market event contracts (tax_prediction_markets: the IRS hasn't decided, so it shows three readings and never picks), Schedule E rentals and royalties with Form 8582 passive loss limits, the Form 8801 prior-year minimum tax credit, Form 5329 IRA and HSA penalty taxes, wash sales across accounts and IRAs from a trade list (tax_check_sales), and what-if comparisons such as Roth conversion sizes (tax_what_if), computed with the IRS's open-source Fact Graph engine (public domain; the IRS does not maintain or endorse this use). It can also start from a filed 2025 return (tax_import_prior_return). ${HOW_TO_USE}` })

// Tool arguments are strict too (a raw shape would be wrapped in a non-strict object).
const tool = (name, description, shape, cb) => server.registerTool(name, { description, inputSchema: zo(shape) }, cb)

tool('tax1099_prepare',
  'Turn Forms 1099-INT, 1099-DIV, 1099-B and 1099-DA into Form 1040 lines (2a, 2b, 3a, 3b, 7a/7b, 16, 25b, digital asset question), Form 8949 rows, Schedule D, Schedule A and Form 1040 lines 12e/12f (standard or itemized), Schedule B, Schedule 1 line 18, Schedule 3 line 1, Form 8960 (net investment income tax), Form 6251 (AMT, including ISO exercises from Form 3921), Form 8863 (education credits, Schedule 3 line 3 and line 29) and the student loan interest deduction (Schedule 1 line 21) for tax year 2026. Returns open questions for the filer, situations outside scope ("stops"), flags (AMT credit, NIIT, QBI), and the IRS passage behind each line. Call this instead of computing anything yourself.',
  Input, guard(async ({ taxYear, ...args }) => {
    const checks = checkInputs(args, taxYear ?? 2026), out = eng(taxYear).evaluate(args)
    // An impossible or unconfirmed unusual number means the return isn't done either, whatever the rules say.
    const open = checks.unusual.filter(u => !u.confirmed)
    const because = [...out.not_complete_because, ...checks.impossible.map(x => `Impossible number at ${x.where}: ${x.problem}`), ...(open.length ? [`${open.length} unusual number(s) the filer hasn't confirmed`] : [])]
    const complete = out.complete && !checks.impossible.length && !open.length
    const suggest = complete && !pinSuggested; if (suggest) pinSuggested = true
    return text({ ...drafts(taxYear), how_to_use: HOW_TO_USE, input_checks: { ...checks, how_to_use: INPUT_CHECKS_HOW_TO_USE }, where_numbers_came_from: trace(args, args.sources), ...out,
      complete, not_complete_because: because, ...(suggest ? { before_filing: `${IP_PIN_SUGGESTION} Mention it once; tax_ip_pin has the steps.` } : {}) })
  }))

tool('tax1099_check_answer',
  'Check numbers that someone (you, another assistant, or the filer) already proposed for 1099-related lines against the rules. Pass the same forms and answers as tax1099_prepare plus the proposed values. Returns agree / disagree / cannot-tell for each line, with the rule and IRS quote that decides it.',
  { ...Input, proposed: z.record(z.union([z.number(), z.boolean()])).describe(`Proposed values keyed by fact name: ${OUTPUT_LINES.map(([p]) => p.slice(1)).join(', ')}`) },
  guard(async ({ proposed, taxYear, ...args }) => {
    const E = eng(taxYear), OUTPUT_LINES = E.OUTPUT_LINES, cite = E.cite
    const out = E.evaluate(args)
    const verdicts = Object.entries(proposed).map(([k, v]) => {
      const line = out.lines.find(l => l.fact === '/' + k.replace(/^\//, ''))
      if (!line) return { fact: k, verdict: 'unknown-line', note: `Not a line this tool computes. Known: ${OUTPUT_LINES.map(([p]) => p.slice(1)).join(', ')}` }
      if (line.value === null) return { fact: k, proposed: v, verdict: 'cannot-tell', note: 'The rules need more answers from the filer first; see questions and stops.' }
      const agree = typeof v === 'number' ? Math.abs(v - line.value) < 0.5 : v === line.value
      return { fact: k, line: line.line, proposed: v, correct: line.value, verdict: agree ? 'agree' : 'disagree', why: agree ? undefined : cite(line.rules) }
    })
    return text({ ...drafts(taxYear), verdicts, input_checks: checkInputs(args, taxYear ?? 2026), questions: out.questions, stops: out.stops.map(s => ({ fact: s.fact, reason: s.reason })), how_to_use: HOW_TO_USE })
  }))

tool('tax_import_forms',
  'Import tax forms from issuer data files instead of reading numbers off a picture. Accepts FDX Tax JSON files and "Intelligent Tax Document" PDFs (PDFs with the FDX data embedded), as offered by some brokers, banks and lenders. Returns an `input` object ready for tax1099_prepare (w2s, retirement, interest, dividends, sales, mortgages, vehicleLoans from Form 1098-VLI), where each item came from, items that need the filer\'s attention, and forms recognized but not used. A plain PDF without embedded data is reported, not guessed at.',
  { paths: z.array(z.string()).optional().describe('Absolute paths to .json or .pdf files on this computer'),
    fdxJson: z.string().optional().describe('FDX Tax JSON text, if you have it directly') },
  guard(async ({ paths = [], fdxJson }) => {
    const r = await importFiles(paths)
    if (fdxJson) { const j = fromFdxJson(JSON.parse(fdxJson), 'pasted JSON'); for (const [k, v] of Object.entries(j.input)) r.input[k] = [...(r.input[k] || []), ...v]; r.items.push(...j.items); r.needs_attention.push(...j.needs_attention); r.not_used.push(...j.not_used); r.broker8949Boxes.push(...j.broker8949Boxes) }
    const check = r.input.sales?.length ? evaluate({ filingStatus: 'single', sales: r.input.sales }) : null
    const boxMismatches = (check?.sales || []).map((s, i) => ({ sale: i, broker: r.broker8949Boxes[i], graph: s.form8949_box }))
      .filter(x => x.broker && x.graph && x.broker !== x.graph)
    const { broker8949Boxes, ...rest } = r
    const sources = seal(r.input, r.items.filter(it => it.target).map(it => ({ where: it.target, how: 'issuer data file', file: it.file })))
    return text({ ...rest, sources, form8949_box_mismatches: boxMismatches,
      how_to_use: 'These numbers came from the issuer\'s own data file, so do not retype or "correct" them. Confirm with the filer that each form is theirs and for 2026, go through needs_attention with them, then pass `input` together with filingStatus, answers and deductions to tax1099_prepare, and pass `sources` along unchanged: the form filler uses it to show which numbers came straight from the issuer and refuses if any of them were edited. Forms under not_used still belong on the return; this tool does not cover them yet. If the broker\'s Form 8949 box differs from the graph\'s, show both to the filer and cite the rule.' })
  }))

tool('tax_import_prior_return',
  'Start 2026 from last year: read a filed 2025 return saved as fillable IRS PDFs (Form 1040 and any of Schedules 1, 2, B, C, D, SE and Form 8606). Also returns check_2025: the filed 2025 lines, ready for tax1099_check_answer with taxYear 2025, to look for mistakes worth amending. Returns the 2025 carryovers as answers for tax1099_prepare (capital loss carryover from Schedule D, IRA basis from Form 8606 line 14), a checklist of 2026 forms to expect (each W-2, 1099 payer from Schedule B, business, benefits), a 2025 baseline (AGI, deduction, tax, refund) to compare with 2026, and items to confirm. Reads only money lines, Schedule B payer names and the Schedule C business name; never names, SSNs, addresses or bank numbers. Printed, flattened or scanned PDFs are reported, not guessed at.',
  { paths: z.array(z.string()).describe('Absolute paths to the 2025 return PDFs on this computer (one file per form, or the forms the filer has)') },
  guard(async ({ paths }) => {
    const r = await importPriorReturn(paths)
    return text({ ...r,
      how_to_use: 'Show the filer each carryover and ask them to confirm it against their filed 2025 return (an amended 2025 return or an IRS notice changes these numbers). Then put carryovers.answers into tax1099_prepare answers, and each Form 8606 line 14 into form8606.<you|spouse>.priorBasis after asking whose it is. Use expected_2026_forms as a checklist: ask whether each form arrived or the income stopped, and ask about new income too; the list only covers what the 2025 return showed. Compare the 2026 result with baseline_2025 and explain big changes, remembering that lines 13a and 13b swap between the two years.' })
  }))

tool('tax_fill_forms',
  'Fill the 2025 IRS PDF forms (Form 1040 and Schedules 1, 1-A, 2, 3, A, B, D, SE, Forms 8949, 8606, 8959) from the same input tax1099_prepare takes, and write them to outDir with a "how each line was figured" page. Fills only lines the checker figured; every other line stays blank and the page says why. Never fills names, SSNs, addresses, bank numbers or signatures: afterwards, tax_add_identity lets the filer add those on a private local page you never see. Refuses while tax1099_prepare still has questions, and (on the filer\'s own computer) until the filer has checked every yes/no answer on the private page from tax_confirm_answers. The filer must review, complete and sign: this does not e-file. taxYear must be 2025 for now.',
  { ...Input, outDir: z.string().describe('Absolute path of a folder to write the filled PDFs into (created if missing, owner-only). Synced folders (iCloud Drive, Desktop/Documents on a Mac, Dropbox, OneDrive, Google Drive, Box) are refused.'),
    allowSyncedFolder: z.boolean().optional().describe('Only when the FILER, told that the folder copies their forms to a cloud service, says to write there anyway. Never set it on your own.'),
    answersConfirmation: z.string().optional().describe('answers_confirmation from tax_confirm_answers_status, after the filer checked every yes/no answer on the private page. Required on the filer\'s own computer; you cannot make one yourself.') },
  guard(async ({ taxYear = 2025, outDir, allowSyncedFolder, answersConfirmation, ...args }) => {
    if (!path.isAbsolute(outDir)) throw new Error('outDir must be an absolute path')
    const { checkConfirmation } = await import('./confirm_answers.mjs')
    const { remoteSession } = await import('./identity.mjs')
    const remote = remoteSession()
    if (!remote) { const why = checkConfirmation(args, answersConfirmation, describeFor(taxYear)); if (why) throw new Error(`Not filled: ${why}. The filer must check every yes/no answer themselves on the private page.`) }
    const { fillForms, writeFilled } = await import('./fill_forms.mjs')
    const { answersToConfirm } = await import('./confirm_answers.mjs')
    const r = await fillForms(args, { taxYear, answers: answersToConfirm(args, describeFor(taxYear)) })
    const wrote = writeFilled(outDir, r, args, { taxYear, allowSyncedFolder })
    return text({ wrote, folder: outDir, where_numbers_came_from: r.sources, filled: r.filled.length, left_blank: r.blanks, stops: r.stops.map(s => s.reason), flags: r.flags.map(f => f.label),
      answers_checked_by_filer: !remote, ...(remote ? { answers_not_checked: `${remote}, so the private answer check page could not be used. The page "how each line was figured" lists every yes/no answer: the filer must read each one before signing.` } : {}),
      how_to_use: 'Tell the filer these are drafts: they must read every line against their documents, fill the blanks listed in left_blank (including names, SSNs and signatures), and sign. Do not describe the forms as complete or ready to file while left_blank or stops are non-empty. An IRS IP PIN, if they have one, also goes on the return: the filer types it on the tax_add_identity page or in their software, never in the chat.' })
  }))

// The answer check page (mcp/confirm_answers.mjs): the filer confirms every yes/no answer, the filing status and
// each unusual number marked as checked, on a 127.0.0.1 page. tax_fill_forms asks for the confirmation it returns.
const unwrap = s => { while (s && ['ZodOptional', 'ZodNullable', 'ZodDefault', 'ZodEffects'].includes(s._def?.typeName)) s = s._def.innerType || s._def.schema; return s }
function zodDescription(p) {
  let s = z.object(Input), d = null
  for (const part of p.replace(/\[\d+\]/g, '.[]').split('.').filter(Boolean)) {
    s = unwrap(s)
    if (part === '[]') { if (s?._def?.typeName === 'ZodArray') s = s._def.type; continue }
    const t = s?._def?.typeName
    s = t === 'ZodObject' ? s.shape[part] : t === 'ZodRecord' ? s._def.valueType : undefined
    if (!s) return null
    d = s.description || unwrap(s)?.description || null
  }
  return d
}
const LIST_NAMES = { w2s: 'W-2', forms1099R: '1099-R', sales: 'sale', dependents: 'dependent', students: 'student', businesses: 'business', rentals: 'rental property', hsa: 'HSA' }
const describeFor = taxYear => p => {
  const z0 = zodDescription(p)
  // zod descriptions talk to the assistant; drop those asides for the filer
  const q = eng(taxYear).answerQuestion(p) || (z0 && z0.replace(/\s*(Ask[^.]*|Never [^.]*|[Tt]rue stops[^.]*|[Ff]alse stops[^.]*|[Yy]es stops[^.]*)(\.|$)/g, '').trim())
  const where = [...p.matchAll(/([A-Za-z0-9_]+)\[(\d+)\]/g)].map(([, l, i]) => `${LIST_NAMES[l] || l} #${Number(i) + 1}`).join(', ')
  return q ? (where ? `${where}: ${q}` : q) : null
}
tool('tax_confirm_answers',
  'Before tax_fill_forms: open a private one-time page on the filer\'s own computer listing, in plain words, every yes/no answer in the input, the filing status, and each unusual number marked as checked. The filer marks each Right or Wrong. Only that page can produce the answers_confirmation that tax_fill_forms needs, and changing any answer afterwards voids it. Never mark answers yourself or guess them to get past a question: ask the filer. The page binds to 127.0.0.1, works once, and closes after 15 minutes. Not available in cloud or remote sessions (there, go through each answer with the filer in the chat).',
  { ...Input },
  guard(async ({ taxYear = 2025, ...args }) => {
    const { startConfirm } = await import('./confirm_answers.mjs')
    const pg = await startConfirm(args, { describe: describeFor(taxYear) })
    const caps = server.server.getClientCapabilities?.() || {}
    if (caps.elicitation?.url) {
      const res = await server.server.elicitInput({ mode: 'url', elicitationId: crypto.randomUUID(), url: pg.url,
        message: `Open a private page on this computer to check the ${pg.count} answers your assistant will use for your tax forms.` })
      if (res.action !== 'accept') { pg.state.close(); return text({ state: res.action === 'decline' ? 'declined' : 'cancelled', how_to_use: 'The filer did not open the page. Nothing was confirmed, so tax_fill_forms will refuse. Ask whether they want to try again.' }) }
      return text({ state: 'waiting', answers_to_check: pg.count, how_to_use: 'When the filer says they sent the page, call tax_confirm_answers_status.' })
    }
    const opened = openInBrowser(pg.url)
    return text({ state: 'waiting', answers_to_check: pg.count, opened_in_browser: opened,
      ...(opened ? {} : { link: pg.url, link_note: 'Give this link to the filer to open in a browser on THIS computer. It works once, for 15 minutes.' }),
      how_to_use: 'Ask the filer to read each answer on the page and mark it Right or Wrong themselves. When they say they sent it, call tax_confirm_answers_status.' })
  }))
tool('tax_confirm_answers_status',
  'Whether the answer check page from tax_confirm_answers is waiting, confirmed, rejected (with the answers the filer marked wrong), expired or closed. When confirmed, returns answers_confirmation for tax_fill_forms.',
  {},
  guard(async () => {
    const { confirmStatus } = await import('./confirm_answers.mjs')
    const s = confirmStatus()
    return text({ ...s, how_to_use: s.state === 'confirmed' ? 'Pass answers_confirmation to tax_fill_forms together with exactly the same input.' : s.state === 'rejected' ? 'Ask the filer about each answer in wrong, in plain words, fix the input, run tax1099_prepare again, then open a new check with tax_confirm_answers.' : s.state === 'waiting' ? 'Still waiting for the filer.' : 'Nothing was confirmed. Call tax_confirm_answers again when the filer is ready.' })
  }))

// The private identity page (mcp/identity.mjs): SSNs, names, address and bank numbers are typed on a page served by
// this process on 127.0.0.1 and go straight into the finished PDFs. Tool answers say only which boxes were filled.
function openInBrowser(url) {
  if (process.env.TAX_GUARD_NO_BROWSER) return false
  try {
    const { spawn } = require_('node:child_process')
    const [cmd, args] = process.platform === 'darwin' ? ['open', [url]] : process.platform === 'win32' ? ['rundll32', ['url.dll,FileProtocolHandler', url]] : ['xdg-open', [url]]
    const c = spawn(cmd, args, { stdio: 'ignore', detached: true }); c.on('error', () => {}); c.unref()
    return true
  } catch { return false }
}
const IDENTITY_TELL = 'Tell the filer, in plain words: the page runs on their own computer; what they type there goes into the finished forms and is never sent to you or the chat. Do not ask them to tell you any of it, and do not open the finished folder or its PDFs yourself.'
tool('tax_add_identity',
  'After tax_fill_forms: open a private one-time page on the filer\'s own computer where THEY type names, SSNs or ITINs, home address, dependents\' names and SSNs, and refund bank numbers. Those go straight into finished copies of the forms in finalDir; the drafts stay as they are. You (the assistant) never see the values: this tool answers only which boxes were filled. Never ask the filer for these details in the chat. The page binds to 127.0.0.1, works once, and closes after 15 minutes.',
  { folder: z.string().describe('Absolute path of the drafts folder tax_fill_forms wrote (must still match its receipt)'),
    finalDir: z.string().describe('Absolute path of a NEW, empty folder for the finished forms, outside the drafts folder and not synced (for example ~/tax-private/2025-final). Suggest the filer block it from AI tools (tax_privacy shows how).'),
    allowSyncedFolder: z.boolean().optional().describe('Only when the FILER, told that the folder copies their forms to a cloud service, says to write there anyway. Never set it on your own.') },
  guard(async ({ folder, finalDir, allowSyncedFolder }, extra) => {
    const { startIdentity } = await import('./identity.mjs')
    const pg = await startIdentity({ folder, finalDir, allowSyncedFolder })
    const home = (await import('node:os')).homedir()
    const rel = pg.state.finalDir.startsWith(home + path.sep) ? '~/' + path.relative(home, pg.state.finalDir) : '/' + pg.state.finalDir
    const block = { why: 'The finished forms hold SSNs. Suggest the filer block AI tools from that folder. For Claude Code, add to ~/.claude/settings.json (the sandbox setting makes the Read rule cover shell commands too):',
      claude_code_settings: { permissions: { deny: [`Read(${rel}/**)`, `Edit(${rel}/**)`] }, sandbox: { enabled: true, allowUnsandboxedCommands: false } } }
    const caps = server.server.getClientCapabilities?.() || {}
    if (caps.elicitation?.url) {
      // The app shows the link to the filer itself and keeps it away from the model (MCP URL elicitation).
      const res = await server.server.elicitInput({ mode: 'url', elicitationId: pg.id, url: pg.url,
        message: 'Open a private page on this computer to type names, SSNs, address and bank details. They go straight into your tax forms and are not shared with the assistant.' })
      if (res.action !== 'accept') { pg.close(); return text({ state: res.action === 'decline' ? 'declined' : 'cancelled', how_to_use: 'The filer did not open the page. Nothing was written. They can fill names, SSNs and bank details by hand in the drafts, or ask to try again.' }) }
      const waited = await Promise.race([pg.done, new Promise(r => setTimeout(() => r(null), 10 * 60 * 1000).unref())])
      if (waited) { try { await server.server.createElicitationCompletionNotifier(pg.id)() } catch {} ; return text({ ...waited, block_this_folder: block, how_to_use: IDENTITY_TELL + ' Then ask them to open the finished forms, read every name and number against their cards and bank records, finish the items in still_for_you, and sign. Run tax_verify_filled_forms on finalDir before they sign.' }) }
      return text({ state: 'waiting', how_to_use: 'The page is still open. When the filer says they are done, call tax_add_identity_status.' })
    }
    const opened = openInBrowser(pg.url)
    return text({ state: 'waiting', finalDir: pg.state.finalDir, opened_in_browser: opened, block_this_folder: block,
      ...(opened ? {} : { link: pg.url, link_note: 'Give this link to the filer to open in a browser on THIS computer. It works once, for 15 minutes, and only shows an empty form: what they type never comes back to the chat.' }),
      how_to_use: (opened ? 'A page opened in the filer\'s web browser (if they do not see it, call tax_add_identity_status). ' : '') + IDENTITY_TELL + ' When they say they submitted it, call tax_add_identity_status.' })
  }))
tool('tax_add_identity_status',
  'Whether the private identity page from tax_add_identity is waiting, done, expired or closed, and which boxes it filled (labels only, never values).',
  {},
  guard(async () => {
    const { identityStatus } = await import('./identity.mjs')
    const s = identityStatus()
    return text({ ...s, how_to_use: s.state === 'done' ? IDENTITY_TELL + ' Ask them to open the finished forms, read every name and number against their cards and bank records, finish still_for_you, and sign. Run tax_verify_filled_forms on finalDir first. If anyone on the return has an IRS IP PIN that was left off the page, it goes in the signature area of Form 1040, or in the software when e-filing: they type it themselves, never in the chat (tax_ip_pin has more).' : s.state === 'waiting' ? 'Still waiting for the filer to submit the page.' : 'Nothing was written. Call tax_add_identity again if the filer wants to.' })
  }))

const Contracts = zo({
  wins: z.number().describe('Total profit on contracts that made money this year (positive), after fees'),
  losses: z.number().describe('Total loss on contracts that lost money this year (positive number), after fees'),
  longTerm: zo({ wins: z.number().optional(), losses: z.number().optional() }).optional().describe('Part of wins and losses on contracts held more than one year'),
  openAtYearEnd: z.number().optional().describe('Gain (+) or loss (-) on contracts still open on December 31, at year-end value'),
})
tool('tax_verify_filled_forms',
  'Check a folder of forms filled by tax_fill_forms against its filing_receipt.json: which files changed or went missing since filling, whether the inputs were edited, and whether those inputs still give the same lines. Use it before the filer signs, or when someone shares a folder and asks whether it was altered. A match shows nothing changed since filling; it does not show the inputs were true.',
  { folder: z.string().describe('Absolute path of the folder tax_fill_forms wrote, or of the finished folder tax_add_identity wrote') },
  guard(async ({ folder }) => {
    if (!path.isAbsolute(folder)) throw new Error('folder must be an absolute path')
    if (fs.existsSync(path.join(folder, 'identity_receipt.json'))) { const { verifyFinal } = await import('./identity.mjs'); return text(await verifyFinal(folder)) }
    const { verifyFilled } = await import('./fill_forms.mjs')
    return text(await verifyFilled(folder))
  }))

tool('tax_prediction_markets',
  'Prediction-market event contracts (Kalshi, Polymarket, Robinhood, sports and election contracts): the IRS has not said how they are taxed. This figures the same year three ways (capital gain or loss, section 1256 60/40, gambling) on top of the rest of the return and shows the tax for each, the forms, the rule each reading relies on, and the traps (the 2026 90% gambling loss limit; gambling losses count only when itemizing). It never picks one. Pass the rest of the return (without the contracts) as for tax1099_prepare, plus the contract totals (from tax_import_pm_statement or the platform\'s yearly statement).',
  { ...Input, contracts: Contracts },
  guard(async ({ taxYear = 2026, contracts, ...args }) => {
    const { compareTreatments } = await import('./prediction_markets.mjs')
    return text({ ...drafts(taxYear), ...(await compareTreatments(args, contracts, { taxYear })) })
  }))

const PersonRecord = zo({
  traditionalBasis: z.number().describe('After-tax money (basis) left in traditional, SEP and SIMPLE IRAs: last Form 8606 line 14'),
  rothContributionBasis: z.number().describe('Regular Roth IRA contributions not yet taken out'),
  rothConversions: z.array(zo({ year: z.number(), taxable: z.number(), nontaxable: z.number() })).describe('Conversions and plan rollovers to a Roth IRA not yet taken out, by year: the part that was taxed (Form 8606 line 18) and the part that was not (line 17)'),
  firstRothYear: z.number().nullable().describe('First year of any Roth IRA contribution or conversion (starts the five-year clock)'),
}).partial()
const IraRecord = zo({ year: z.number().describe('The tax year this record is the end of'), people: zo({ you: PersonRecord.optional(), spouse: PersonRecord.optional() }) })
const ThisYearIra = zo({ you: zo({ rothContributions: z.number().optional(), nondeductibleContributions: z.number().optional() }).optional(),
  spouse: zo({ rothContributions: z.number().optional(), nondeductibleContributions: z.number().optional() }).optional() }).optional()
  .describe('Contributions made FOR this tax year (including ones made by the April deadline): regular Roth contributions, and nondeductible traditional contributions (Form 8606 line 1)')
tool('tax_ira_basis',
  'Keep the IRA record that Form 8606 needs year to year: after-tax basis in traditional IRAs, Roth contributions and each Roth conversion by year (taxed and untaxed parts), and the Roth five-year clock. mode "start": turn last year\'s record into this year\'s form8606 answers for tax1099_prepare (and whether a code T payout has met five years). mode "roll_forward": after this year\'s return checks out, figure next year\'s record from it (Form 8606 line 14, conversions added, Roth payouts taken out contributions first, then oldest conversions). Early Roth payouts within five years of a conversion owe the 10% tax on the taxed part (the recapture amount): the record is what lets the checker find it.',
  { mode: z.enum(['start', 'roll_forward']), record: IraRecord.optional().describe('Last year\'s record (from this tool\'s roll_forward, or built from past Forms 8606 with the filer). Leave out if the filer has never had IRA basis, a Roth IRA or a conversion.'),
    thisYear: ThisYearIra, taxYear, return_input: zo(Input).partial().optional().describe('roll_forward only: the same input tax1099_prepare took for this year, once it has no questions or stops') },
  guard(async ({ mode, record, thisYear = {}, taxYear = 2026, return_input }) => {
    const L = await import('./ira_ledger.mjs')
    if (mode === 'start') {
      if (!record) return text({ form8606: {}, notes: ['No record: start with zero basis and no conversions. Ask the filer whether they ever made nondeductible IRA contributions, Roth contributions or conversions; if so, build the record from their past Forms 8606 first.'] })
      const r = L.inputsFromRecord(record, taxYear, thisYear)
      return text({ ...r, record_summary: L.describeRecord(record, taxYear - 1), citations: eng(taxYear).cite(L.RECORD_RULES),
        how_to_use: 'Merge form8606 into the tax1099_prepare input (form8606.you / form8606.spouse) and use rothFiveYearsMet to answer the five-year question on any code T 1099-R. Read the record summary back to the filer first: it is only as good as the past Forms 8606 behind it.' })
    }
    if (!return_input) throw new Error('roll_forward needs return_input: the same input tax1099_prepare took for this year')
    const out = eng(taxYear).evaluate(return_input)
    if (out.questions.length) throw new Error(`The return still has ${out.questions.length} open questions; answer them in tax1099_prepare first`)
    if (out.stops.length) throw new Error(`The return has situations the checker doesn't cover (${out.stops.map(s => s.reason).join('; ')}); the record can't be rolled forward from it`)
    const r = L.rollForward(record || null, out, taxYear, thisYear)
    return text({ next_record: r.record, steps: r.steps, summary: L.describeRecord(r.record, taxYear), citations: eng(taxYear).cite(L.RECORD_RULES),
      how_to_use: 'Give the filer next_record to keep with this year\'s return (they will need it next year, and for any Roth payout in the next five years). Walk them through steps. It holds no names or account numbers.' })
  }))

tool('tax_estimated_tax',
  'Underpayment penalty for this year (Form 2210, regular method, IRS rates per quarter) and next year\'s quarterly estimated payments (Form 1040-ES worksheet lines 12-15). Pass the same input tax1099_prepare took (once it has no questions or stops), last year\'s tax and AGI, and the dated estimated payments. Shows the safe harbors (90% of this year, 100% or 110% of last year), each installment, which payment paid it and how many days late, and the penalty. Does not figure the annualized income method (Schedule AI) or actual withholding dates: it flags when those might help.',
  { ...Input,
    priorYear: zo({ tax: z.number().describe('Last year\'s tax figured like Form 2210 line 4: Form 1040 line 22 plus the same Schedule 2 taxes, minus refundable credits'), agi: z.number().describe('Last year\'s AGI (Form 1040 line 11)') }).optional(),
    noPriorReturn: z.boolean().optional().describe('No return last year, or last year was shorter than 12 months'),
    estimatedPayments: z.array(zo({ date: z.string().describe('YYYY-MM-DD, the day paid (postmark if mailed)'), amount: z.number() })).optional(),
    priorYearOverpaymentApplied: z.number().optional().describe('Last year\'s refund applied to this year\'s estimated tax'),
    filingDate: z.string().optional().describe('YYYY-MM-DD the return is (or will be) filed and the balance paid; default April 15'),
    paidWithReturn: z.number().optional(), withholding: z.number().optional().describe('Only when the checker can\'t figure withholding (it says so): Form 1040 line 25d plus Schedule 3 line 11'),
    otherTaxes: z.number().optional(), otherRefundableCredits: z.number().optional(),
    nextYear: zo({ expectedTax: z.number().optional().describe('Next year\'s expected total tax (1040-ES line 11c), if the filer has an estimate'), expectedWithholding: z.number().optional(), overpaymentApplied: z.number().optional() }).optional() },
  guard(async ({ taxYear = 2026, priorYear, noPriorReturn, estimatedPayments, priorYearOverpaymentApplied, filingDate, paidWithReturn, withholding, otherTaxes, otherRefundableCredits, nextYear, ...args }) => {
    const { estimatedTax } = await import('./estimated_tax.mjs')
    const opts = Object.fromEntries(Object.entries({ priorYear, noPriorReturn, estimatedPayments, priorYearOverpaymentApplied, filingDate, paidWithReturn, withholding, otherTaxes, otherRefundableCredits, nextYear }).filter(([, v]) => v !== undefined))
    return text({ ...drafts(taxYear), ...(await estimatedTax(args, opts, { taxYear })),
      how_to_use: 'State the penalty and the next-year payments from this result only. Explain the safe harbor the filer met or missed (Part I lines 5, 8, 9) and show the worksheet rows for any penalty. The IRS figures and bills the penalty itself; filing Form 2210 is needed only to claim a waiver or use the annualized method (see flags). Next year\'s payments assume the filer pays each one on time.' })
  }))

tool('tax_check_sales',
  'Wash sale and basis checker for stock and fund sales. Brokers report a wash sale (1099-B box 1g) only when the shares were bought back in the same account; a buy-back in another account, the spouse\'s account or an IRA within 30 days before or after a loss sale is still a wash sale. Give every buy and sell of the year (and of December before / January after) across all accounts; it matches replacements share by share (earliest purchase first), moves the disallowed loss and holding period to the replacement shares (or marks it lost for good when bought in an IRA), checks the broker\'s basis and the short/long term, and returns salesPatch: washSaleFound, washBasisAdded and term to put on the matching sales in tax1099_prepare. Same symbol, or symbols the filer groups, counts as substantially identical; that judgment is the filer\'s.',
  { trades: z.array(zo({
      id: z.string().optional().describe('Any label; a sell names the buy it sells with lot'),
      date: z.string().describe('YYYY-MM-DD trade date'), action: z.enum(['buy', 'sell']), symbol: z.string(), shares: z.number(),
      amount: z.number().describe('Buy: total cost with fees. Sell: proceeds after fees (1099-B box 1d)'),
      account: z.string().optional().describe('A label such as "Brokerage 1" (no account numbers)'),
      accountType: z.enum(['taxable', 'ira', 'roth_ira', 'other_retirement']).optional().describe('Default taxable'),
      owner: z.enum(['you', 'spouse']).optional(),
      lot: z.string().optional().describe('Sell: id of the buy being sold (else first in, first out in that account)'),
      acquired: z.string().optional().describe('Sell: date acquired (1099-B box 1b) when the buy is not in the list'),
      basis: z.number().optional().describe('Sell: the broker\'s basis (1099-B box 1e)'),
      reportedWash: z.number().optional().describe('Sell: 1099-B box 1g (0 if blank)'),
      saleIndex: z.number().int().optional().describe('Sell: index of this sale in tax1099_prepare\'s sales list, so salesPatch can point at it'),
      term: z.enum(['short', 'long']).optional().describe('Sell: the term typed on the return, to check it') })),
    identicalGroups: z.array(z.array(z.string())).optional().describe('Symbols the filer treats as substantially identical, e.g. [["VOO","IVV"]]'),
    taxYear },
  guard(async ({ trades, identicalGroups, taxYear: y = 2026 }) => {
    const { checkSales, WASH_RULES } = await import('./wash_sales.mjs')
    return text({ ...checkSales(trades, { taxYear: y, identicalGroups }), citations: eng(y).cite(WASH_RULES),
      how_to_use: 'Tell the filer each finding in plain words, starting with unreported wash sales and losses lost for good in IRAs. Put salesPatch amounts on the matching sales (washSaleFound, washBasisAdded, term) and then answer hasUnreportedWashSale = false in tax1099_prepare, only if every trade in every account was listed. carriedIntoHeldShares is basis the filer must keep for next year. Whether different symbols are substantially identical is the filer\'s call.' })
  }))

tool('tax_what_if',
  'Compare the same return several ways: each scenario is the checked input with a change, run through the same rules, so a what-if never uses a rough estimate. Pass the tax1099_prepare input (once it has no questions or stops) plus scenarios (a JSON merge patch and/or items to append, e.g. a bigger W-2 or an extra 1099-R) and/or rothConversion (a sweep of conversion amounts with the IRA value for the pro-rata rule). Returns for each: AGI, taxable income, regular tax, AMT, other taxes, total tax, refund or balance due, the change from the base, the rate on each step of a sweep, the marginal rate on the next $1,000 of interest (phase-outs, Social Security, NIIT and AMT included) and the form lines that moved.',
  { ...Input,
    scenarios: z.array(zo({ name: z.string(), patch: z.record(z.any()).optional().describe('JSON merge patch on the input: objects merge, lists and values replace, null removes'),
      append: z.record(z.array(z.any())).optional().describe('Items to add to input lists, e.g. { "retirement": [ {...} ] }') })).optional(),
    rothConversion: zo({ person: z.enum(['you', 'spouse']).optional(), amounts: z.array(z.number()).describe('Amounts to try, e.g. [0, 10000, 25000, 50000]'),
      traditionalIraValue: z.number().optional().describe('December 31 value of all traditional, SEP and SIMPLE IRAs if nothing were converted (needed unless form8606 gives yearEndValue)'),
      basis: z.number().optional().describe('After-tax basis in traditional IRAs (last Form 8606 line 14); default 0'),
      under59Half: z.boolean().optional() }).optional(),
    probe: z.number().optional().describe('Size of the marginal-rate probe (default $1,000 of interest)') },
  guard(async ({ taxYear = 2026, scenarios, rothConversion, probe, ...args }) => {
    const { whatIf } = await import('./what_if.mjs')
    return text({ ...(await whatIf(args, { scenarios, rothConversion, probe, knownKeys: Object.keys(Input) }, { taxYear })),
      how_to_use: 'Show the filer a small table (scenario, AGI, total tax, change, rate on the step) and explain the biggest lines that moved in plain words. Say what is not counted: state tax, Medicare premiums (IRMAA) two years later, next year\'s tax, and investment returns. Do not recommend an amount; lay out the trade-off.' })
  }))

tool('tax_privacy',
  'Where the filer\'s tax data goes and how to protect it: what stays on this computer, what goes to the AI company, the training and retention settings to check in Claude and ChatGPT (personal and work accounts), and safe habits. Call it when the filer asks about privacy or before they share any documents.',
  {}, guard(async () => text({ ...PRIVACY_NOTICE, how_to_use: 'Walk the filer through the settings for the app they are using now. Do not claim the chat itself is private.' })))

tool('tax_ip_pin',
  'The IRS Identity Protection PIN (IP PIN), a free six-digit number that helps stop a thief from filing a return with the filer\'s SSN: how to get one and which route fits, what to do when it is lost or never came, why an e-filed return was rejected, and how to spot a scam about it. Call it when the filer mentions an IP PIN, identity theft, a rejected return, or a call, text, email or letter claiming to be from the IRS. Takes no personal details: never ask for, repeat or write down a PIN.',
  { situation: z.enum(SITUATIONS).describe('get_one; lost_or_not_received; return_rejected; suspicious_message (any contact asking for a PIN or claiming to be the IRS)'),
    canUseOnlineAccount: z.boolean().optional().describe('The filer can sign in to, or verify their identity for, an IRS online account. Leave out if unknown.'),
    under18: z.boolean().optional().describe('The PIN is for someone under 18'),
    lastFiledAgi: z.number().optional().describe('get_one only: adjusted gross income on the last return filed. Form 15227 has an income limit.'),
    lastFiledJointly: z.boolean().optional().describe('get_one only: that return was married filing jointly') },
  guard(async args => {
    const { rules, ...advice } = ipPinAdvice(args)
    return text({ ...advice, citations: eng(2026).cite(rules),
      how_to_use: 'Explain this in plain words, shortest route first. Never ask for the PIN. If the filer typed one in the chat, do not repeat it: tell them to delete that message and to enter it only in their tax software. pages_checked is when the web-page details were read; send them to official_pages for today\'s status.' })
  }))

tool('tax_import_pm_statement',
  'Read prediction-market profit-and-loss or trade-history exports (CSV files from Kalshi, Polymarket, Robinhood and similar) into the totals tax_prediction_markets needs: wins, losses and the part held over a year. Columns are matched by name; unclear rows are reported, not guessed. Check the totals against the platform\'s yearly statement.',
  { paths: z.array(z.string()).describe('Absolute paths to CSV exports on this computer'), year: z.number().optional().describe('Keep only contracts closed in this year') },
  guard(async ({ paths, year }) => {
    const { readStatementFiles } = await import('./import_pm.mjs')
    return text({ ...readStatementFiles(paths, { year }), how_to_use: 'Read the totals back to the filer and compare them with the platform statement. Then call tax_prediction_markets with contracts set to these totals.' })
  }))

tool('tax1099_box_rule',
  'Look up what a single box on Form W-2, 1099-R, 1099-INT, 1099-DIV, 1099-B or 1099-DA means and where it goes on the 2026 return, with the exact IRS wording. Use this to answer "where does box X go?" questions.',
  { form: z.enum(['W-2', '1099-R', 'SSA-1099', 'RRB-1099', '1099-INT', '1099-DIV', '1099-B', '1099-DA']), box: z.string().describe('Box label as printed, e.g. "1b", "9", or for W-2 box 12 "12 D"'), taxYear },
  guard(async ({ form, box, taxYear }) => {
    const r = eng(taxYear).rulesForBox(form, box)
    return r ? text(r) : text(`No encoded rule for ${form} box ${box}. Encoded boxes: 1099-INT ${INT_BOXES.join(', ')}; 1099-DIV ${DIV_BOXES.join(', ')}; 1099-B ${SALE_BOX_LIST.B.join(', ')}; 1099-DA ${SALE_BOX_LIST.DA.join(', ')}; W-2 1-8, 10, 11, 12 (codes ${W2_CODES.join(', ')}), 13, 17/19. Do not guess; see the form's own "Instructions for Recipient".`)
  }))

tool('tax1099_get_rule',
  'Get one rule record by id (as cited in other results): plain-language statement, kind (exact / judgment / stop), and its IRS sources with page, quote, file hash and download URL.',
  { id: z.string(), taxYear },
  guard(async ({ id, taxYear }) => {
    const { RULE_BY_ID, RULES, cite } = eng(taxYear)
    const r = RULE_BY_ID[id]
    return r ? text(cite([id])[0]) : text(`No rule "${id}". Known ids: ${RULES.map(r => r.id).join(', ')}`)
  }))

tool('tax1099_coverage',
  'What this tool covers, what it refuses (stops), which IRS document versions it is pinned to, and how it was tested. Call this before relying on it for anything beyond 1099-INT, 1099-DIV, 1099-B and 1099-DA.',
  { taxYear },
  guard(async ({ taxYear: y = 2026 }) => {
    const { RULES, DICTIONARY_INFO } = eng(y)
    const manifest = JSON.parse(fs.readFileSync(new URL('../irs_sources/manifest.json', import.meta.url)))
    const docs = [...new Set(RULES.flatMap(r => r.sources.map(s => s.doc)))].map(d => ({ doc: d, url: manifest[d].url, sha256: manifest[d].versions.at(-1).sha256.slice(0, 12), fetched: manifest[d].versions.at(-1).first_seen }))
    return text({
      tax_year: y,
      ...(y === 2025 ? { year_2025: Y2025_NOTES } : {}),
      covers: ['Gambling winnings (Schedule 1 line 8b, in full) and losses (Schedule A: only when itemizing; from 2026 the lesser of 90% of losses or winnings), Form 6781 section 1256 net gain split 40/60 onto Schedule D lines 4 and 11, and prediction-market event contracts figured three ways side by side (tax_prediction_markets; the IRS has not decided which applies), with a CSV statement reader (tax_import_pm_statement)', 'Start from the 2025 return: fillable 2025 Form 1040, Schedules 1, 2, B, C, D, SE and Form 8606 PDFs give the capital loss carryover, IRA basis, a 2026 forms checklist and a 2025 baseline (tax_import_prior_return)', 'Form W-2: line 1a (box 1), line 25a, excess social security credit per person (Schedule 3 line 11), Additional Medicare Tax and its withholding (Form 8959 Parts I and V, Schedule 2 line 17b, line 25c), state tax withheld into Schedule A line 5a, the $24,500 deferral limit check, box 12 codes routed to stops or flags', 'Self-employment: Form 1099-NEC (box 1a, backup withholding), Schedule C per business (lines 1-31, standard mileage at 72.5/76 cents, 50% meals, simplified home office), Schedule SE per person (92.35%, $184,500 wage base less W-2 boxes 3 and 7, 12.4% and 2.9%), Schedule 2 lines 4 and 11 (Form 8959 Part IV), Schedule 1 lines 3 and 15, QBI and estimated-tax flags', 'Form 8606 Parts I and II per person: nondeductible contributions and basis, the pro-rata share across all traditional, SEP and SIMPLE IRAs (line 10), taxable conversions (line 18), taxable payouts (line 15c), basis carried to 2027 (line 14), contribution over $8,600 flagged', 'Form 1099-R: IRA vs. pension lines 4a/4b and 5a/5b, traditional IRA taxable from box 1, 60-day rollovers, direct rollovers (G, H), qualified charitable distributions up to $111,000, qualified Roth payouts (Q, T), the 10% additional tax on code 1 payouts (Schedule 2 line 5), withholding', 'Forms SSA-1099 and RRB-1099: line 6a (box 5 total, negative forms offsetting), line 6b by the Social Security Benefits Worksheet with the $25,000/$32,000/$0 base amounts and the 85% ceiling, line 6d, withholding (SSA box 6, RRB box 10)', 'Schedule 1-A (line 13a): W-2 code TP tips up to $25,000 and code TT overtime up to $12,500/$25,000 with the $100-per-$1,000 phase-down, new U.S.-assembled vehicle loan interest up to $10,000 with the $200-per-$1,000 phase-down, the $6,000 senior deduction per person with the 6% phase-down; joint filing and SSN rules', 'AGI (lines 1z, 9, 10, 11a) when the filer has no other income; taxable income (line 15)', 'Form 1099-INT boxes ' + INT_BOXES.join(', '), 'Form 1099-DIV boxes ' + DIV_BOXES.join(', '), 'Form 1099-B and 1099-DA sales: Form 8949 boxes A-L, Schedule D lines 1a-21, wash sales reported by the broker, employer stock (RSU/ESPP/option) basis correction, missing basis, 2025 capital loss carryover, $3,000/$1,500 loss limit', 'Standard deduction (including age 65/blind) and Schedule A: medical over 7.5% of AGI, state and local taxes with the 2026 $40,400 cap and phase-down, Form 1098 mortgage interest and points, mortgage insurance premiums with the AGI phase-out, charity above the 0.5% floor, the 5.4% top-bracket trim, and line 12f for non-itemizers', 'Schedule B', 'Schedule 1 line 18', 'Schedule 3 line 1 (no-Form-1116 case)', 'Qualified Dividends and Capital Gain Tax Worksheet', '2026 Tax Table and rate schedules', 'Education credits (Form 8863): American opportunity credit per student (100% of the first $2,000, 25% of the next $2,000, 40% refundable unless the under-24 test applies), lifetime learning credit (20% of up to $10,000 per return), the $80,000-$90,000 / $160,000-$180,000 MAGI phase-out, the Credit Limit Worksheet (Schedule 3 line 3, taken before the child tax credit), 1098-T boxes as starting points, the 2026 SSN rule', 'Student loan interest deduction (Schedule 1 line 21): up to $2,500 with the worksheet phase-out, less interest paid from 529 earnings', 'Form 8801 credit for prior-year minimum tax (Parts I-III from last year\'s Form 6251 numbers; credit to Schedule 3 line 6b, carryforward to next year)', 'Form 5329 Parts I, III, IV, VII and IX per person: early payouts with exceptions (10%; 25% for SIMPLE IRAs in the first 2 years), excess traditional and Roth IRA contributions (6%, with the Pub. 590-A Roth limit worksheet), excess HSA contributions, missed RMDs (25%, 10% if corrected)', 'Schedule E Part I rentals and royalties (lines 3-26, fair rental and personal-use days) with Form 8582 passive loss limits: the $25,000 allowance for active participation and its phase-out, per-property allocation and carryforward; rental income in NIIT', 'Wash sales across accounts, a spouse\'s accounts and IRAs from a trade list (tax_check_sales: Pub. 550 matching, basis and holding period carried to replacement shares, broker basis and term checks)', 'What-if comparisons on the same rules (tax_what_if: patches, Roth conversion sweeps, step and marginal rates)'],
      stops: RULES.filter(r => r.kind === 'stop').map(r => ({ rule: r.id, statement: r.statement })),
      judgment_questions: RULES.filter(r => r.kind === 'judgment').map(r => ({ rule: r.id, statement: r.statement })),
      not_covered: ['Recharacterizations, returned contributions, a 2026 contribution together with an unconverted payout (Pub. 590-B worksheet), early payouts with basis, Form 5329 Parts II, V, VI and VIII (education, Archer MSA, ABLE and Coverdell accounts), the Simplified Method for annuities, plan loans and other special 1099-R codes', 'Pub. 590-A and Pub. 915 worksheets (IRA contribution with a workplace plan, foreign or savings-bond exclusions), the lump-sum election (line 6c), repayments over $3,000 (section 1341), Schedule F farms, partnerships and K-1s, Form 8829 home office, Form 4562 depreciation (typed only), hobby income, Schedule SE optional methods and church income, SE health insurance and SEP/solo 401(k) deductions (asked per business for QBI only), 1040-ES estimated payments, 1099-G, other Schedule 1 income and adjustments (AGI is typed and labeled unchecked then)', 'Lines 1b-1h (allocated or unreported tips, dependent care, adoption benefits, excess deferrals), railroad (RRTA) pay, statutory employees', 'Education credit special cases: recapture, prior-year 1098-T adjustments (boxes 4 and 6), Form 8862, excluded foreign income (one question; yes stops); the student loan deduction when AGI is typed (flagged)', 'Credits other than the foreign tax credit, child, dependent, earned income, child care and education credits; Form 8995-A (QBI above the threshold or with K-1s: typed as line 13b); Schedule 1-A tips or overtime reported on 1099s or Form 4137', 'Form 6251 lines 2b-2f, 2h, 2j-3 (asked as one question; yes stops), Form 8801 special cases (foreign earned income, prior-year 1041 or 2555), Form 8960 lines 4b, 5-7, 9a and 10 (K-1s, other passive income: one question; yes stops)', 'Schedule E Parts II-V (partnerships, S corps, estates, REMICs), depreciation (Form 4562: typed), homes used personally and rented 15+ days, short-term vacation rentals, real estate professionals, at-risk limits (Form 6198), self-rentals and other Form 8582 special cases (stops)', 'Wash sales for short sales, options and dealers; deciding what is substantially identical', 'State returns'],
      rules_checked: RULES_CHECKED,
      caution: y === 2025 ? 'Pinned to the final 2025 forms and instructions.' : 'Sources include IRS DRAFT 2026 instructions; drafts can change before final release. Re-run fetch_irs_sources.py and the checks before filing season.',
      tests: y === 2025 ? Y2025_TESTS : ['315 of 315 quotes verified verbatim', 'Prediction markets: every tax in the three-way comparison worked by hand (tests/prediction_markets.test.mjs)', '283 two-source amount checks', '16,496 of 16,496 Tax Table lookups', 'Random households vs. independent references: 3,000 (tax), 1,691 (sales and Schedule D), 2,000 (deductions), 2,000 (W-2s through tax), 2,000 (1099-R), 2,000 (Social Security, against Pub. 915 Worksheet 1), 2,000 (Schedule 1-A), 2,000 (Form 8606 Roth conversions and basis), 2,000 (self-employment: Schedule C, Schedule SE, Form 8959 Part IV)', '180 worked scenarios (mistakes an assistant is likely to make, plus IRS ATS scenario 3 Schedule D inputs)', '53 of 53 planted mistakes caught', 'FDX importer: 56 of 56 published sample forms accounted for; embedded PDF data matches JSON', 'Prior-year importer: filled 2025 IRS forms read back line by line; carryovers feed the 2026 engine; names and SSNs never echoed; flattened, wrong-year and broken PDFs refused'],
      engine: { name: 'IRS Fact Graph (github.com/IRS-Public/fact-graph)', commit: DICTIONARY_INFO.engineCommit, facts: DICTIONARY_INFO.facts },
      documents: docs,
    })
  }))

await server.connect(new StdioServerTransport())
