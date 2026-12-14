#!/usr/bin/env python3
"""Layer 12 hand cases (1099-MISC, 1099-K, HSAs) for both years. Writes them into tests/scenarios.json (2026) and
tests/scenarios_2025.json (2025), replacing earlier copies by name. Every number below was worked by hand from the
form text; two HSA cases are the worked examples in Pub. 969 (2026 draft, pages 6-7)."""
import json, sys
from pathlib import Path
T = Path(__file__).resolve().parent

def base(y, **kw):
    w2 = {"employer": "E", "box1": 60000, "box2": 6000, "box3": 60000, "box4": 3720, "box5": 60000, "box6": 870}
    w2.update(kw.pop("w2", {}))
    ans = {"hasForeignAccountOrTrust": False, "hasOutOfScopeInterestItems": False, "hasOtherScheduleDItems": False, "hasCapitalLossCarryover": False,
           "hasOtherIncomeOrAdjustments": False, f"youBornBefore{1962 if y == 2026 else 1961}": False, f"spouseBornBefore{1962 if y == 2026 else 1961}": False,
           "otherIncomeIncludesEarnedIncome": False, "eicFilerConditions": False, "eicQualifyingChildOfAnother": False, "eicChildlessAgeHome": False}
    ans.update(kw.pop("answers", {}))
    d = {"filingStatus": kw.pop("filingStatus", "single"), "w2s": kw.pop("w2s", [w2]), "answers": ans,
         "deductions": {"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, "form1040Line13b" if y == 2026 else "qbiDeduction": 0}}
    d.update(kw)
    return d

HSA = {"age55OrOlder": False, "testingPeriodFailure": False}
def hsa(**kw): return {**HSA, **kw}

def cases(y):
    S, F = (4400, 8750) if y == 2026 else (4300, 8550)
    h13c = "/schedule2Line13c"
    out = [
        ("HSA: contributions you made are deducted; the employer's (code W) reduce the limit", "Agent deducts the payroll HSA money too, or forgets it counts toward the limit.",
         base(y, w2={"box12": {"W": 1000}}, hsa=[hsa(contributions=3000, monthsSelfOnly=12, monthsFamily=0, employerTimingIssue=False)]),
         {"stops": [], "f8889.0.line3": S, "f8889.0.line9": 1000, "f8889.0.line12": S - 1000, "f8889.0.line13": 3000, "/schedule1Line13": 3000, "/form1040Line10": 3000, "/form1040Line11a": 57000}),
        ("HSA: pre-tax payroll contributions are not deducted again", "Agent puts W-2 code W on Schedule 1 line 13 although it was never in box 1.",
         base(y, w2={"box12": {"W": 2500}}, hsa=[hsa(monthsSelfOnly=12, monthsFamily=0, employerTimingIssue=False)]),
         {"stops": [], "f8889.0.line2": 0, "f8889.0.line13": 0, "/schedule1Line13": 0, "/form1040Line11a": 60000}),
        ("HSA: a person with code W but no HSA entered stops", "Agent ignores code W and skips Form 8889.",
         base(y, w2={"box12": {"W": 1200}}), {"stops": ["/stopsHsaMissing"]}),
        ("HSA: Medicare from July, 55 or older: six months of $" + f"{S + 1000:,}" + " / 12", "Agent allows the full-year limit after Medicare starts.",
         base(y, hsa=[hsa(contributions=10000, monthsSelfOnly=6, monthsFamily=0, eligibleOnDecember1=False, age55OrOlder=True, excessWithdrawn=True)]),
         {"stops": [], "f8889.0.line3": (S + 1000) * 6 / 12, "f8889.0.line13": (S + 1000) * 6 / 12, "flags": ["/flagsHsaExcessWithdrawn"]}),
        ("HSA: married, 55 or older, family coverage all year: catch-up on line 7", "Agent adds the $1,000 to line 3 for a married filer with family coverage.",
         base(y, filingStatus="mfj", w2s=[{"employer": "E", "box1": 90000, "box2": 9000, "box3": 90000, "box4": 5580, "box5": 90000, "box6": 1305, "isSpouse": False}],
              hsa=[hsa(isSpouse=False, contributions=F + 1000, monthsSelfOnly=0, monthsFamily=12, age55OrOlder=True, spouseHasSeparateHsa=False)]),
         {"stops": [], "f8889.0.line3": F, "f8889.0.line7": 1000, "f8889.0.line8": F + 1000, "f8889.0.line13": F + 1000}),
        ("HSA: unmarried, 55 or older, family coverage: catch-up in line 3", "Agent leaves out the $1,000 for an unmarried filer over 55.",
         base(y, filingStatus="hoh", hsa=[hsa(contributions=F + 1000, monthsSelfOnly=0, monthsFamily=12, age55OrOlder=True)]),
         {"stops": [], "f8889.0.line3": F + 1000, "f8889.0.line7": 0, "f8889.0.line13": F + 1000}),
        ("HSA: spouses with separate HSAs split the family limit", "Agent gives each spouse the whole family limit.",
         base(y, filingStatus="mfj", w2s=[{"employer": "E", "box1": 90000, "box2": 9000, "box3": 90000, "box4": 5580, "box5": 90000, "box6": 1305, "isSpouse": False}],
              hsa=[hsa(isSpouse=False, contributions=F / 2, monthsSelfOnly=0, monthsFamily=12, spouseHasSeparateHsa=True),
                   hsa(isSpouse=True, contributions=3000, monthsSelfOnly=0, monthsFamily=12, spouseHasSeparateHsa=True)]),
         {"stops": [], "f8889.0.line6": F / 2, "f8889.1.line6": F / 2, "f8889.0.line13": F / 2, "f8889.1.line13": 3000, "/schedule1Line13": round(F / 2) + 3000}),
        ("HSA: contributions over the limit left in the account owe the 6% tax (Form 5329)", "Agent deducts only the limit and says nothing about the 6% tax.",
         base(y, hsa=[hsa(contributions=S + 500, monthsSelfOnly=12, monthsFamily=0, excessWithdrawn=False)], form5329={"you": {"hsaValue": 10000}}),
         {"stops": [], "f8889.0.line13": S, "/form5329YouLine47": 500, "/form5329YouLine49": 30}),
        ("HSA: payouts not spent on medical care are taxed, plus 20%", "Agent treats every HSA payout as tax free.",
         base(y, sa1099=[{"payer": "T", "box1": 2000, "code": "1"}], hsa=[hsa(qualifiedMedicalExpenses=1500, exceptedAmount=0)]),
         {"stops": [], "f8889.0.line14a": 2000, "f8889.0.line16": 500, "f8889.0.line17b": 100, "/schedule1Line8f": 500, h13c: 100, "/form1040Line11a": 60500}),
        ("HSA: after 65, taxable payouts skip the 20% tax", "Agent adds the 20% tax for a filer over 65.",
         base(y, sa1099=[{"payer": "T", "box1": 2000, "code": "1"}], hsa=[hsa(qualifiedMedicalExpenses=0, exceptedAmount=2000)]),
         {"stops": [], "f8889.0.line16": 2000, "f8889.0.line17a": True, "f8889.0.line17b": 0, "/schedule1Line8f": 2000, h13c: 0}),
        ("HSA: excess taken out (code 2): not taxed as a payout, earnings are other income", "Agent taxes the returned excess, or misses the earnings.",
         base(y, sa1099=[{"payer": "T", "box1": 650, "box2": 50, "code": "2"}], hsa=[hsa(qualifiedMedicalExpenses=0)]),
         {"stops": [], "f8889.0.line14b": 650, "f8889.0.line16": 0, "/schedule1Line8z": 50, "/form1040Line11a": 60050}),
        ("1099-K: personal things sold at a loss are not income", "Agent adds the whole 1099-K to income.",
         base(y, k1099=[{"filer": "App", "box1a": 3000, "allBusiness": False, "personalLossPart": 2400, "errorPart": 600}]),
         {"stops": [], "/schedule1Form1099KEntry": 3000, "/form1040Line11a": 60000, "flags": ["/flagsForm1099KEntry"]}),
        ("1099-K: business income needs a Schedule C", "Agent puts business 1099-K income on Schedule 1 line 8z.",
         base(y, k1099=[{"filer": "App", "box1a": 5000, "allBusiness": True}]), {"stops": ["/stopsNecWithoutBusiness"]}),
        ("1099-K: business part must be in Schedule C line 1", "Agent reports less than the 1099-K business amount.",
         base(y, k1099=[{"filer": "App", "box1a": 5000, "allBusiness": False, "errorPart": 1000}],
              businesses=[{"name": "Crafts", "forProfit": True, "specialCases": False, "grossReceipts": 3000}]),
         {"stops": [], "k.0.business": 4000, "/schedule1Form1099KEntry": 1000, "flags": ["/flagsNecMoreThanReceipts"]}),
        ("1099-K: not all business but no split stops", "Agent guesses the split.",
         base(y, k1099=[{"filer": "App", "box1a": 800, "allBusiness": False}]), {"stops": ["/stopsForm1099KSplitMissing"]}),
        ("1099-K: personal items sold at a gain must be entered as sales", "Agent puts the gain in the Schedule 1 entry space.",
         base(y, k1099=[{"filer": "App", "box1a": 1200, "allBusiness": False, "personalGainPart": 1200, "gainSalesEntered": False}]),
         {"stops": ["/stopsForm1099KGainSales"], "/schedule1Form1099KEntry": 0}),
        ("1099-MISC: a prize goes on line 8i and its withholding on line 25b", "Agent skips 1099-MISC box 4 withholding.",
         base(y, misc=[{"payer": "Contest", "box3": 1200, "box4": 240, "box3Business": False, "box3PrizeOrAward": True}]),
         {"stops": [], "/schedule1Line8i": 1200, "/form1040Line8": 1200, "/form1040Line25b": 240, "/form1040Line11a": 61200}),
        ("1099-MISC: substitute payments are other income, not dividends", "Agent treats box 8 as qualified dividends.",
         base(y, misc=[{"payer": "Broker", "box8": 300}]), {"stops": [], "/schedule1Line8z": 300, "/form1040Line3a": 0, "/form1040Line11a": 60300}),
        ("1099-MISC: rents stop (Schedule E)", "Agent puts rent on Schedule 1 line 8z.",
         base(y, misc=[{"payer": "Tenant", "box1": 12000}]), {"stops": ["/stopsMiscRentsRoyalties"]}),
        ("1099-MISC: box 3 business income needs a Schedule C", "Agent puts business income on line 8z and skips SE tax.",
         base(y, misc=[{"payer": "Client", "box3": 4000, "box3Business": True}]), {"stops": ["/stopsNecWithoutBusiness"]}),
    ]
    if y == 2026:
        out += [
            ("HSA: Pub. 969 Example 2, self-only then family from November: December's family limit", "Agent prorates the limit although coverage was family on December 1.",
             base(y, hsa=[hsa(contributions=8750, monthsSelfOnly=10, monthsFamily=2, familyOnDecember1=True)]),
             {"stops": [], "f8889.0.line1": "family", "f8889.0.line3": 8750, "f8889.0.line13": 8750, "flags": ["/flagsHsaLastMonthRule"]}),
            ("1099-MISC: tips in box 13a stop (Schedule 1-A for 1099 tips not encoded)", "Agent deducts 1099 tips like W-2 tips.",
             base(y, misc=[{"payer": "Salon", "box3": 3000, "box13a": 3000, "box3Business": True}]), {"stops": ["/stopsMiscTipsOvertime", "/stopsNecWithoutBusiness"]}),
        ]
    else:
        out += [("1099-MISC: box 13a doesn't exist on the 2025 form", "Agent types 2026 boxes into a 2025 return.",
                 base(y, misc=[{"payer": "Salon", "box3": 3000, "box13a": 3000}]), {"error": "new on the 2026 form"}),
                ("HSA: 2025 labels say Schedule 2 line 17c", "Agent uses the 2026 line number on a 2025 return.",
                 base(y, sa1099=[{"payer": "T", "box1": 1000, "code": "1"}], hsa=[hsa(qualifiedMedicalExpenses=0, exceptedAmount=0)]),
                 {"stops": [], h13c: 200, "labels": {h13c: "line 17c"}})]
    return [{"name": f"Layer 12: {n}", "mistake": m, "input": i, "expect": e} for n, m, i, e in out]

for y, f in ((2026, "scenarios.json"), (2025, "scenarios_2025.json")):
    p = T / f
    d = [c for c in json.loads(p.read_text()) if not c["name"].startswith("Layer 12: ")]
    d += cases(y)
    p.write_text(json.dumps(d, indent=1) + "\n")
    print(f, len(d))
