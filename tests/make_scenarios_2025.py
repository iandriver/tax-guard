#!/usr/bin/env python3
"""Writes tests/scenarios_2025.json: worked 2025 cases, each aimed at a 2025-vs-2026 mix-up. Amounts worked by hand from the 2025 forms."""
import json
base = {"hasForeignAccountOrTrust": False, "hasOtherScheduleDItems": False, "hasCapitalLossCarryover": False, "hasOutOfScopeInterestItems": False,
        "hasOtherIncomeOrAdjustments": False, "youBornBefore1961": False}
ded = {"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, "qbiDeduction": 0}
def A(**k): return {**base, **k}
def Dd(**k): return {**ded, **k}
S = []
def sc(name, mistake, inp, expect): S.append({"name": name, "mistake": mistake, "input": inp, "expect": expect})
sc("2025 standard deduction, not 2026's", "Agent uses the 2026 joint standard deduction ($32,200) on a 2025 return.",
   {"filingStatus": "mfj", "w2s": [{"employer": "E", "box1": 100000, "box5": 100000, "isSpouse": False}], "answers": A(spouseBornBefore1961=False, deferralsOverLimitAreCatchUp=True), "deductions": Dd()},
   {"/form1040Line12e": 31500, "/form1040Line15": 68500, "/form1040Line16": 7746})
sc("Age 65 or blind adds $2,000 single in 2025", "Agent adds the 2026 extra amount ($2,050).",
   {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 40000, "box5": 40000}], "answers": A(), "deductions": Dd(agedBlindBoxes=1)},
   {"/form1040Line12e": 17750})
sc("Tipped senior: box 7 tips, overtime from pay records, senior deduction", "Agent looks for W-2 code TP/TT, which 2025 W-2s don't have, and misses the deductions.",
   {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 60000, "box5": 60000, "box7": 8000, "qualifiedOvertime": 3000}],
    "answers": A(youBornBefore1961=True, tipsQualify=True, schedule1AValidSsn=True, schedule1AOtherItems=False), "deductions": Dd(agedBlindBoxes=1)},
   {"/form1040Line12e": 17750, "/schedule1ALine15": 8000, "/schedule1ALine27": 3000, "/schedule1ALine43": 6000, "/form1040Line13a": 17000,
    "/form1040Line15": 25250, "/form1040Line16": 2795})
sc("Tips: the filer's own record replaces box 7", "Agent deducts box 7 when the employee's tip records show less.",
   {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 50000, "box5": 50000, "box7": 9000, "qualifiedTips": 6500}],
    "answers": A(tipsQualify=True, schedule1AValidSsn=True, schedule1AOtherItems=False), "deductions": Dd()},
   {"/schedule1ALine15": 6500, "/form1040Line13a": 6500})
sc("SALT cap is $40,000 for 2025", "Agent uses the 2026 cap of $40,400.",
   {"filingStatus": "single", "answers": A(hasOtherIncomeOrAdjustments=True, schedule1AOtherItems=False),
    "deductions": Dd(hasExcludedForeignIncome=False, adjustedGrossIncome=200000, stateLocalIncomeOrSalesTax=30000, realEstateTax=15000)},
   {"ded.scheduleA.5e": 40000})
sc("SALT cap phases down above $500,000 in 2025", "Agent starts the phase-down at the 2026 $505,000.",
   {"filingStatus": "single", "answers": A(hasOtherIncomeOrAdjustments=True, schedule1AOtherItems=False),
    "deductions": Dd(hasExcludedForeignIncome=False, adjustedGrossIncome=550000, stateLocalIncomeOrSalesTax=40000, realEstateTax=10000)},
   {"ded.scheduleA.5e": 25000})
sc("Mortgage insurance premiums are not deductible in 2025", "Agent deducts Form 1098 box 5 (that returns in 2026).",
   {"filingStatus": "mfj", "mortgages": [{"box1": 18000, "box2": 400000, "box5": 1200}],
    "answers": A(hasOtherIncomeOrAdjustments=True, spouseBornBefore1961=False, schedule1AOtherItems=False),
    "deductions": Dd(hasExcludedForeignIncome=False, adjustedGrossIncome=150000, mortgageSpecialSituations=False, stateLocalIncomeOrSalesTax=9000, realEstateTax=8000)},
   {"ded.scheduleA.8a": 18000, "ded.scheduleA.10": 18000, "flags": ["/flagsMortgageInsuranceNotDeductible"]})
sc("No 0.5% floor on charity in 2025", "Agent applies the 2026 floor and trims gifts.",
   {"filingStatus": "single", "answers": A(hasOtherIncomeOrAdjustments=True, schedule1AOtherItems=False),
    "deductions": Dd(hasExcludedForeignIncome=False, adjustedGrossIncome=100000, cashGifts=1000)},
   {"ded.scheduleA.14": 1000})
sc("No 5.4% top-bracket trim in 2025", "Agent trims itemized deductions for a high earner (starts in 2026).",
   {"filingStatus": "single", "answers": A(hasOtherIncomeOrAdjustments=True, schedule1AOtherItems=False),
    "deductions": Dd(hasExcludedForeignIncome=False, adjustedGrossIncome=1000000, stateLocalIncomeOrSalesTax=50000, cashGifts=100000, investmentInterest=0)},
   {"ded.itemizedDeductions": 110000, "/form1040Line12e": 110000})
sc("Excess social security uses the 2025 maximum $10,918.20", "Agent uses the 2026 maximum ($11,439).",
   {"filingStatus": "single", "w2s": [{"employer": "A", "box1": 112903, "box3": 112903, "box4": 7000, "box5": 112903},
                                      {"employer": "B", "box1": 112903, "box3": 112903, "box4": 7000, "box5": 112903}], "answers": A(), "deductions": Dd()},
   {"/schedule3Line11": 3082})
sc("Additional Medicare Tax goes on 2025 Schedule 2 line 11", "Agent uses 2026's line 17b, which 2025 doesn't have.",
   {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 300000, "box5": 300000, "box6": 5250}], "answers": A(), "deductions": Dd()},
   {"/schedule2Line11": 900})
sc("Business miles at 70 cents all of 2025", "Agent uses the 2026 rates (72.5 and 76 cents).",
   {"filingStatus": "single", "businesses": [{"name": "Shop", "grossReceipts": 50000, "milesJanJun": 5000, "milesJulDec": 5000}],
    "answers": A(), "deductions": Dd()},
   {"schedC.0.line9": 7000})
sc("Social security wage base is $176,100 for 2025 SE tax", "Agent caps SE tax at 2026's $184,500.",
   {"filingStatus": "single", "businesses": [{"name": "Consulting", "grossReceipts": 200000, "forProfit": True, "specialCases": False, "materiallyParticipated": True, "allAtRisk": True}], "answers": A(), "deductions": Dd()},
   {"/schedule2Line4": 27193, "/schedule1Line15": 13597})
sc("10% early payout tax goes on 2025 Schedule 2 line 8", "Agent puts it on line 5 (2026's line).",
   {"filingStatus": "single", "retirement": [{"payer": "IRA", "box1": 10000, "box2a": 10000, "codes": "1", "ira": True, "rolledOver": 0, "earlyExceptionClaimed": False}],
    "answers": A(iraBasisOrConversion=False), "deductions": Dd()},
   {"/schedule2Line5": 1000})
sc("2026 W-2 codes TP and TT are refused for 2025", "Agent copies a 2026-style W-2 into a 2025 return.",
   {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 50000, "box12": [{"code": "TP", "amount": 4000}]}], "answers": A(), "deductions": Dd()},
   {"error": "doesn't exist on 2025 W-2s"})
sc("The 2025 senior cutoff is January 2, 1961", "Agent asks the 2026 question (born before 1962) for a 2025 return.",
   {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 50000}], "answers": {**A(), "youBornBefore1962": True}, "deductions": Dd()},
   {"error": "for 2025 use youBornBefore1961"})
sc("QBI is line 13a on the 2025 Form 1040", "Agent puts the QBI deduction on 13b (2026's line).",
   # Schedule C profit 20,000: SE tax deduction 1,413, QBI 18,587, 20% = 3,717; line 11 = 70,000 - 1,413 - 15,750 = 52,837 (limit 10,567)
   {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 50000}], "businesses": [{"name": "Shop", "forProfit": True, "specialCases": False, "grossReceipts": 20000}],
    "answers": A(qbiOtherSources=False, qbiHasCarryforward=False), "deductions": Dd()},
   {"/form1040Line13b": 3717, "labels": {"/form1040Line13b": "line 13a", "/form1040Line13a": "line 13b"}})
sc("Form 8606 basis never goes below zero", "Rounding line 10 to 5 places makes line 13 a few cents more than the basis; the carryforward must be 0, not negative. Found on a real 2025 return.",
   {"filingStatus": "mfj", "retirement": [{"payer": "IRA", "box1": 35642.41, "box2a": 35642.41, "codes": "2", "ira": True, "convertedToRoth": 35642.41, "rolledOver": 0, "isSpouse8606": False}],
    "form8606": {"you": {"priorBasis": 25161, "nondeductibleContributions": 0, "yearEndValue": 0}, "spouse": {"priorBasis": 0, "nondeductibleContributions": 0, "yearEndValue": 0}},
    "answers": A(spouseBornBefore1961=False, iraBasisOrConversion=True, iraSpecialCases=False), "deductions": Dd()},
   {"/form8606YouLine14": 0, "/form1040Line4b": 10481})

# Layer 10: gambling (no 90% limit in 2025) and section 1256
for _s in json.loads('[{"name": "Gambling winnings are reported in full, not net of losses", "mistake": "Agent reports only the net gain: $10,000 won and $10,000 lost becomes $0 of income.", "input": {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 60000, "box2": 6000, "box5": 60000}], "answers": {"hasForeignAccountOrTrust": false, "hasOtherScheduleDItems": false, "hasCapitalLossCarryover": false, "hasOutOfScopeInterestItems": false, "hasOtherIncomeOrAdjustments": false, "youBornBefore1961": false, "deferralsOverLimitAreCatchUp": true}, "deductions": {"canBeClaimedAsDependent": false, "hasOtherItemizedDeductions": false, "qbiDeduction": 0, "medicalExpenses": 0}, "gambling": {"winnings": 10000, "losses": 10000}}, "expect": {"/schedule1Line8b": 10000, "/form1040Line8": 10000, "/form1040Line11a": 70000, "/form1040Line12e": 15750, "/form1040Line15": 54250, "flags": ["/flagsGamblingLossesLostToStandardDeduction"]}}, {"name": "Gambling losses only help an itemizer, up to winnings", "mistake": "Agent deducts all losses against winnings while taking the standard deduction.", "input": {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 60000, "box2": 6000, "box5": 60000}], "answers": {"hasForeignAccountOrTrust": false, "hasOtherScheduleDItems": false, "hasCapitalLossCarryover": false, "hasOutOfScopeInterestItems": false, "hasOtherIncomeOrAdjustments": false, "youBornBefore1961": false, "deferralsOverLimitAreCatchUp": true}, "deductions": {"canBeClaimedAsDependent": false, "hasOtherItemizedDeductions": false, "qbiDeduction": 0, "medicalExpenses": 0, "mortgageSpecialSituations": false, "stateLocalIncomeOrSalesTax": 4000}, "gambling": {"winnings": 20000, "losses": 15000}, "mortgages": [{"box1": 20000, "box2": 300000}]}, "expect": {"/scheduleAGamblingLosses": 15000, "/itemizes": true, "/form1040Line12e": 39000, "/form1040Line11a": 80000}}, {"name": "Gambling losses never exceed winnings", "mistake": "Agent deducts a net gambling loss against wages.", "input": {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 60000, "box2": 6000, "box5": 60000}], "answers": {"hasForeignAccountOrTrust": false, "hasOtherScheduleDItems": false, "hasCapitalLossCarryover": false, "hasOutOfScopeInterestItems": false, "hasOtherIncomeOrAdjustments": false, "youBornBefore1961": false, "deferralsOverLimitAreCatchUp": true}, "deductions": {"canBeClaimedAsDependent": false, "hasOtherItemizedDeductions": false, "qbiDeduction": 0, "medicalExpenses": 0}, "gambling": {"winnings": 2000, "losses": 9000}}, "expect": {"/scheduleAGamblingLosses": 2000, "/schedule1Line8b": 2000}}, {"name": "Negative gambling totals are refused", "mistake": "Agent enters a net gambling loss as negative winnings.", "input": {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 60000, "box2": 6000, "box5": 60000}], "answers": {"hasForeignAccountOrTrust": false, "hasOtherScheduleDItems": false, "hasCapitalLossCarryover": false, "hasOutOfScopeInterestItems": false, "hasOtherIncomeOrAdjustments": false, "youBornBefore1961": false, "deferralsOverLimitAreCatchUp": true}, "deductions": {"canBeClaimedAsDependent": false, "hasOtherItemizedDeductions": false, "qbiDeduction": 0, "medicalExpenses": 0}, "gambling": {"winnings": -3000}}, "expect": {"error": "can\'t be negative"}}, {"name": "Section 1256 gain is 40% short-term, 60% long-term", "mistake": "Agent treats a futures (or claimed 1256) gain as all short-term because the contracts were held a few days.", "input": {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 60000, "box2": 6000, "box5": 60000}], "answers": {"hasForeignAccountOrTrust": false, "hasOtherScheduleDItems": false, "hasCapitalLossCarryover": false, "hasOutOfScopeInterestItems": false, "hasOtherIncomeOrAdjustments": false, "youBornBefore1961": false, "deferralsOverLimitAreCatchUp": true}, "deductions": {"canBeClaimedAsDependent": false, "hasOtherItemizedDeductions": false, "qbiDeduction": 0, "medicalExpenses": 0}, "form6781": {"netGain": 10000}}, "expect": {"/form6781Line8": 4000, "/form6781Line9": 6000, "/scheduleDLine4": 4000, "/scheduleDLine11": 6000, "/form1040Line7a": 10000, "/scheduleDRequired": true, "flags": ["/flagsSection1256Disclosure"]}}, {"name": "A section 1256 loss is a capital loss, limited to $3,000", "mistake": "Agent deducts the whole futures loss against wages.", "input": {"filingStatus": "single", "w2s": [{"employer": "E", "box1": 60000, "box2": 6000, "box5": 60000}], "answers": {"hasForeignAccountOrTrust": false, "hasOtherScheduleDItems": false, "hasCapitalLossCarryover": false, "hasOutOfScopeInterestItems": false, "hasOtherIncomeOrAdjustments": false, "youBornBefore1961": false, "deferralsOverLimitAreCatchUp": true}, "deductions": {"canBeClaimedAsDependent": false, "hasOtherItemizedDeductions": false, "qbiDeduction": 0, "medicalExpenses": 0}, "form6781": {"netGain": -8000}}, "expect": {"/scheduleDLine4": -3200, "/scheduleDLine11": -4800, "/form1040Line7a": -3000}}]'):
    S.append(_s)
# ---- layer 11: family credits, 2025 amounts ----
FAM = dict(owesScheduleTwoPartOne=False, hasOtherNonrefundableCredits=False, ctcFilerSsn=True, eicFilerConditions=True, eicQualifyingChildOfAnother=False,
           careProviderQualifies=True, spouseStudentOrDisabled=False, priorYearCareExpenses=False, dependentCareBenefitSpecialCases=False, spouseBornBefore1961=False)
def kid(age, **k): return {"relationship": "child", "age": age, "taxId": "ssn", "livedWithYouOverHalfYear": True, "filesJointReturn": False, "providedOverHalfOwnSupport": False,
                           "citizenOrResident": True, "otherCanClaimAsQualifyingChild": False, "livedInUsOverHalfYear": True, **k}
def w2(x, **k): return {"employer": "E", "box1": x, "box3": x, "box4": round(x * 0.062, 2), "box5": x, "box6": round(x * 0.0145, 2), **k}
sc("2025 child care credit rate falls to 20%, not 2026's 35%", "Agent uses the 2026 Form 2441 table (50% down to 35%) on a 2025 return.",
   {"filingStatus": "mfj", "w2s": [w2(80000, isSpouse=False), w2(2500, isSpouse=True)], "dependents": [kid(5, careExpenses=5000)], "answers": A(**FAM), "deductions": Dd()},
   # line 6 = $2,500 (spouse's earned income); AGI $82,500 is over $43,000, so 20% -> $500. Tax on $51,000: $2,385 + 12% x $27,175 = $5,646
   {"/form2441Line6": 2500, "/form2441Line8": 0.2, "/schedule3Line2": 500, "/form1040Line16": 5646, "/form1040Line19": 2200, "/form1040Line22": 2946})
sc("2025 EIC phase-out starts at $23,350 (head of household, 2 children)", "Agent uses the 2026 EIC Table ($23,890) on a 2025 return.",
   {"filingStatus": "hoh", "w2s": [w2(25000)], "dependents": [kid(3), kid(8)], "answers": A(**FAM), "deductions": Dd()},
   # row $25,000-$25,050, middle $25,025: $7,152 - 21.06% x ($25,025 - $23,350) = $6,799.25 -> $6,799 (2026's table gives $7,077)
   {"/form1040Line27a": 6799})
sc("2025 qualifying relative income limit is $5,200", "Agent uses the 2026 limit ($5,300).",
   {"filingStatus": "single", "w2s": [w2(70000)], "dependents": [{"relationship": "parent", "age": 72, "taxId": "ssn", "livedWithYouOverHalfYear": False, "filesJointReturn": False,
     "citizenOrResident": True, "qualifyingChildOfAnother": False, "grossIncome": 5250, "youProvidedOverHalfSupport": True}], "answers": A(**FAM), "deductions": Dd()},
   {"/schedule8812Line6": 0, "/form1040Line19": 0})
sc("2025 dependent care benefits are excluded only up to $5,000", "Agent uses the 2026 exclusion ($7,500) on a 2025 return.",
   {"filingStatus": "hoh", "w2s": [w2(60000, box10=7500)], "dependents": [kid(6, careExpenses=8000)], "answers": A(**FAM), "deductions": Dd()},
   # Part III: line 20 = $7,500, line 21 = $5,000, line 25 = $5,000, line 26 = $2,500 taxable on line 1e
   {"/form2441Line25": 5000, "/form2441Line26": 2500, "/form1040Line1e": 2500, "/form1040Line1z": 62500})
with open(__import__('pathlib').Path(__file__).parent / 'scenarios_2025.json', 'w') as f: json.dump(S, f, indent=1)
