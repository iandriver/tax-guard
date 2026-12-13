#!/usr/bin/env python3
"""Layer 15 hand cases (education credits, Form 8863; student loan interest, Schedule 1 line 21) for both years.
Writes them into tests/scenarios.json (2026) and tests/scenarios_2025.json (2025), replacing earlier copies by name.
Worked by hand from the form text (arithmetic in each case's 'work'). Regular tax comes from the Tax Table
(tests/tax_table_<year>.json, itself checked against the printed table). The 2025 cases follow Pub. 970 (2025) examples."""
import json
from pathlib import Path
T = Path(__file__).resolve().parent

def w2(x, spouse=False): return {"employer": "E", "box1": x, "isSpouse": spouse}

def base(y, **kw):
    b = 1962 if y == 2026 else 1961
    ans = {"hasForeignAccountOrTrust": False, "hasOutOfScopeInterestItems": False, "hasOtherScheduleDItems": False, "hasCapitalLossCarryover": False,
           "hasOtherIncomeOrAdjustments": False, f"youBornBefore{b}": False, f"spouseBornBefore{b}": False, "schedule1AValidSsn": True,
           "otherIncomeIncludesEarnedIncome": False, "eicFilerConditions": False, "eicQualifyingChildOfAnother": False, "eicChildlessAgeHome": False,
           "niitOtherItems": False, "amtOtherItems": False, "owesScheduleTwoPartOne": False, "hasOtherNonrefundableCredits": False,
           "educationSpecialCases": False, "educationFilerIdOk": True, "aotcRefundNotAllowed": False}
    if y == 2026: ans["publicBenefitEligible"] = True
    ans.update(kw.pop("answers", {}))
    d = {"filingStatus": kw.pop("filingStatus", "single"), "answers": ans,
         "deductions": {"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, **kw.pop("deductions", {})}}
    if d["filingStatus"] == "mfs": d["deductions"]["spouseItemizes"] = False
    d.update(kw)
    return d

def stu(tuition, **kw):
    s = {"name": kw.pop("name", "S"), "isDependent": False, "received1098T": True, "idOk": True, "tuitionPaid": tuition,
         "aotcClaimed4Years": False, "halfTimeDegree": True, "firstFourYearsDone": False, "felonyDrug": False}
    s.update(kw); return s
GRAD = {"firstFourYearsDone": True}
LOAN = lambda x: {"studentLoanInterestPaid": x}
CHILD10 = {"relationship": "child", "age": 10, "taxId": "ssn", "livedWithYouOverHalfYear": True, "filesJointReturn": False, "providedOverHalfOwnSupport": False,
           "citizenOrResident": True, "otherCanClaimAsQualifyingChild": False, "livedInUsOverHalfYear": True}

def cases(y):
    if y == 2026:
        return [
        ("AOTC is 100% of the first $2,000 and 25% of the next $2,000; 40% is refundable", "Agent gives the whole $2,500 as a refund, or credits all $5,600 paid.",
         "AGI 39,250 (line 4 50,750, so line 6 is 1.000). Line 27 = min(5,600, 4,000) = 4,000; 28 2,000; 29 500; 30 2,500. Line 8 = 40% = 1,000 (line 29); "
         "line 9 1,500. TI 23,150, tax 2,533 (Tax Table): line 19 1,500; line 22 = 2,533 - 1,500 = 1,033.",
         base(y, w2s=[w2(39250)], students=[stu(5600)]),
         {"stops": [], "stu.0.line27": 4000, "stu.0.line28": 2000, "stu.0.line29": 500, "stu.0.line30": 2500, "f8863.6": 1, "f8863.7": 2500, "f8863.8": 1000,
          "f8863.9": 1500, "/form1040Line16": 2533, "f8863.19": 1500, "/schedule3Line3": 1500, "/form1040Line22": 1033, "/form1040Line29": 1000}),
        ("Scholarships and 529-paid expenses come off; books bought elsewhere count for the AOTC", "Agent forgets the scholarship or the 529 payout, or drops off-campus books.",
         "9,000 tuition + 600 books - 3,000 scholarship - 2,000 used for a tax-free 529 payout = 4,600; line 27 4,000; line 30 2,500.",
         base(y, filingStatus="mfj", w2s=[w2(100000)], students=[stu(9000, isDependent=True, courseMaterials=600, taxFreeAssistance=3000, paidWith529=2000)]),
         {"stops": [], "stu.0.adjustedExpenses": 4600, "stu.0.line27": 4000, "stu.0.line30": 2500, "f8863.7": 2500, "f8863.8": 1000, "f8863.19": 1500,
          "flags": ["/flagsEducationScholarshipChoice"]}),
        ("No tax owed: the refundable 40% is still paid", "Agent says a credit can't help someone with no tax.",
         "HOH, AGI 24,125 is under the 24,150 standard deduction: tax 0. 6,000 - 5,500 scholarship = 500; line 7 500; line 8 200; line 9 300; line 19 0.",
         base(y, filingStatus="hoh", w2s=[w2(24125)], students=[stu(6000, taxFreeAssistance=5500)]),
         {"stops": [], "stu.0.line30": 500, "f8863.7": 500, "f8863.8": 200, "f8863.9": 300, "/form1040Line16": 0, "f8863.19": 0, "/form1040Line29": 200}),
        ("Joint MAGI of $165,000 keeps 0.750 of the AOTC", "Agent phases out from $180,000 down, or uses $160,000 as a cliff.",
         "Line 4 = 180,000 - 165,000 = 15,000; line 6 = 15,000 / 20,000 = 0.750; line 7 = 2,500 x 0.750 = 1,875; line 8 750; line 9 1,125 (tax far larger).",
         base(y, filingStatus="mfj", w2s=[w2(165000)], students=[stu(5000, isDependent=True)]),
         {"stops": [], "f8863.4": 15000, "f8863.6": 0.75, "f8863.7": 1875, "f8863.8": 750, "f8863.9": 1125, "f8863.19": 1125, "/form1040Line29": 750}),
        ("A graduate student gets the lifetime learning credit, phased out the same way", "Agent gives a graduate student the AOTC.",
         "Line 25 yes: LLC. Line 10 6,600; 12 = 20% = 1,320; line 15 = 180,000 - 161,000 = 19,000; line 17 0.950; line 18 1,254; no refundable part.",
         base(y, filingStatus="mfj", w2s=[w2(161000)], students=[stu(6600, **GRAD)]),
         {"stops": [], "stu.0.line31": 6600, "f8863.10": 6600, "f8863.11": 6600, "f8863.12": 1320, "f8863.15": 19000, "f8863.17": 0.95, "f8863.18": 1254,
          "f8863.19": 1254, "/form1040Line29": 0}),
        ("The $10,000 lifetime learning limit is per return, not per student", "Agent allows $2,000 per student.",
         "Two graduate students 7,000 + 8,000 = 15,000; line 11 10,000; line 12 2,000; line 18 2,000 (MAGI 50,000 is under 80,000; tax on 33,900 is over 3,000).",
         base(y, w2s=[w2(50000)], students=[stu(7000, **GRAD), stu(8000, name="T", **GRAD)]),
         {"stops": [], "f8863.10": 15000, "f8863.11": 10000, "f8863.12": 2000, "f8863.18": 2000, "f8863.19": 2000}),
        ("A student under 24 supported by parents gets no refundable part", "Agent pays the 40% refund to a 20-year-old student filer.",
         "Line 7 box: line 8 0, line 9 = line 7 = 2,500. TI 13,900, tax 1,423: line 19 1,423; the rest is lost.",
         base(y, w2s=[w2(30000)], students=[stu(4500)], answers={"aotcRefundNotAllowed": True}),
         {"stops": [], "f8863.7": 2500, "f8863.7Box": True, "f8863.8": 0, "f8863.9": 2500, "/form1040Line16": 1423, "f8863.19": 1423, "/form1040Line29": 0}),
        ("Married filing separately: no education credit and no student loan deduction", "Agent claims either one on a separate return.",
         "Form 8863 instructions, who cannot claim; Schedule 1 line 21 instructions.",
         base(y, filingStatus="mfs", w2s=[w2(50000)], students=[stu(4000)], deductions=LOAN(1000)),
         {"stops": [], "/schedule3Line3": 0, "/form1040Line29": 0, "/schedule1Line21": 0, "flags": ["/flagsEducationNotAllowed"]}),
        ("At or over $90,000 MAGI (single) there is no credit, and the student questions aren't asked", "Agent claims a partial credit above the limit.",
         "Line 4 = 90,000 - 95,000 < 0: no credit.",
         base(y, w2s=[w2(95000)], students=[{"name": "S", "tuitionPaid": 4000, "isDependent": False}]),
         {"stops": [], "f8863.7": 0, "f8863.19": 0, "flags": ["/flagsEducationNotAllowed"], "noQuestions": ["students[0].halfTimeDegree", "students[0].received1098T"]}),
        ("Student loan interest phases out to three decimals, and the lower AGI then sets the credit", "Agent uses AGI after the deduction inside its own worksheet.",
         "Line 1 = min(3,100, 2,500) = 2,500; line 4 92,000; line 6 7,000; line 7 = 7,000 / 15,000 = 0.467; line 8 1,167.50; line 21 = 1,332.50, rounded 1,333. "
         "AGI 90,667 is over 90,000: no education credit.",
         base(y, w2s=[w2(92000)], students=[stu(4000)], deductions=LOAN(3100), answers={"studentLoanQualifies": True}),
         {"stops": [], "sli.1": 2500, "sli.4": 92000, "sli.6": 7000, "sli.7": 0.467, "sli.8": 1167.5, "/schedule1Line21": 1333, "/adjustedGrossIncome": 90667,
          "f8863.7": 0}),
        ("2026 joint student loan phase-out starts at $175,000", "Agent uses 2025's $170,000.",
         "Line 6 = 185,000 - 175,000 = 10,000; line 7 = 10,000 / 30,000 = 0.333; line 8 = 2,500 x 0.333 = 832.50; line 21 = 1,667.50, rounded 1,668.",
         base(y, filingStatus="mfj", w2s=[w2(185000)], deductions=LOAN(2750), answers={"studentLoanQualifies": True}),
         {"stops": [], "sli.1": 2500, "sli.6": 10000, "sli.7": 0.333, "sli.8": 832.5, "/schedule1Line21": 1668, "/form1040Line10": 1668}),
        ("New for 2026: no SSN valid for work, no education credit", "Agent applies the 2025 TIN rule (an ITIN was enough) to 2026.",
         "The filer answers no to the SSN question: neither credit.",
         base(y, w2s=[w2(40000)], students=[stu(4000)], answers={"educationFilerIdOk": False}),
         {"stops": [], "f8863.7": 0, "/form8863Needed": False, "flags": ["/flagsEducationNotAllowed"]}),
        ("A dependent student without an SSN is left out", "Agent claims a credit for a dependent with an ITIN in 2026.",
         "The student's line is left out; no credit.",
         base(y, filingStatus="mfj", w2s=[w2(100000)], students=[stu(4000, isDependent=True, idOk=False)]),
         {"stops": [], "f8863.1": 0, "f8863.7": 0, "flags": ["/flagsEducationNo1098T"]}),
        ("No Form 1098-T and no exception: the student is left out", "Agent claims the credit without the 1098-T.",
         "Line 22a(2) no, and no exception: not eligible.",
         base(y, w2s=[w2(50000)], students=[stu(4000, received1098T=False)]),
         {"stops": [], "f8863.7": 0, "flags": ["/flagsEducationNo1098T"]}),
        ("A 1098-T box 4 or 6 amount (an earlier year's adjustment) stops", "Agent ignores box 4 and box 6.",
         "Special-cases question answered yes.",
         base(y, w2s=[w2(50000)], students=[stu(4000)], answers={"educationSpecialCases": True}),
         {"stops": ["/stopsEducationSpecialCases"]}),
        ("The education credit comes before the child tax credit", "Agent takes the child tax credit first and the education credit from what is left.",
         "TI 40,000 - 32,200 = 7,800; tax 783. AOTC line 9 1,500; line 19 = min(1,500, 783) = 783. Schedule 8812 line 13 = 783 - 783 = 0, so line 19 of Form 1040 is 0 "
         "(the child credit can go to the refundable ACTC instead).",
         base(y, filingStatus="mfj", w2s=[w2(40000)], dependents=[CHILD10], students=[stu(4000, isDependent=True)],
              answers={"ctcFilerSsn": True, "careProviderQualifies": True, "spouseStudentOrDisabled": False, "priorYearCareExpenses": False}),
         {"stops": [], "/form1040Line16": 783, "f8863.9": 1500, "f8863.19": 783, "/schedule3Line3": 783, "/schedule8812Line13": 0, "/form1040Line19": 0}),
        ]
    return [
        ("Pub. 970 (2025) Example 1: Bill's $2,500 credit", "Agent counts room and board or makes the whole credit refundable.",
         "AGI 39,250; TI 23,500; tax 2,585 (as in Pub. 970). Line 30 2,500; line 8 1,000; line 9 1,500; line 19 1,500; tax after credits 1,085.",
         base(y, w2s=[w2(39250)], students=[stu(5600)]),
         {"stops": [], "stu.0.line30": 2500, "f8863.8": 1000, "f8863.9": 1500, "/form1040Line16": 2585, "f8863.19": 1500, "/form1040Line22": 1085, "/form1040Line29": 1000}),
        ("Pub. 970 (2025) student loan example: joint phase-out starts at $170,000", "Agent uses 2026's $175,000 for 2025.",
         "Line 1 2,500; line 6 = 185,000 - 170,000 = 15,000; line 7 0.500; line 8 1,250; deduction 1,250 (Pub. 970 chapter 4).",
         base(y, filingStatus="mfj", w2s=[w2(185000)], deductions=LOAN(2750), answers={"studentLoanQualifies": True}),
         {"stops": [], "sli.6": 15000, "sli.7": 0.5, "sli.8": 1250, "/schedule1Line21": 1250}),
        ("2025: a filer without a TIN loses only the AOTC", "Agent applies the 2026 SSN rule to 2025, or allows the AOTC without a TIN.",
         "No TIN by the due date: no AOTC, but the lifetime learning credit is allowed. 5,000 x 20% = 1,000.",
         base(y, w2s=[w2(40000)], students=[stu(5000)], answers={"educationFilerIdOk": False}),
         {"stops": [], "f8863.1": 0, "stu.0.line31": 5000, "f8863.12": 1000, "f8863.18": 1000, "f8863.19": 1000, "/form1040Line29": 0}),
    ]

for y, f in ((2026, "scenarios.json"), (2025, "scenarios_2025.json")):
    p = T / f
    d = [c for c in json.loads(p.read_text()) if not c["name"].startswith("Layer 15: ")]
    for name, mistake, work, inp, exp in cases(y):
        d.append({"name": "Layer 15: " + name, "mistake": mistake, "work": work, "input": inp, "expect": exp})
    p.write_text(json.dumps(d, indent=1) + "\n")
    print(f"{f}: {len(cases(y))} layer 15 cases")
