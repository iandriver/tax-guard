#!/usr/bin/env python3
"""Layer 16 hand cases (Roth IRA payouts: Form 8606 Part III and Form 5329 Part I) for both years.
Writes them into tests/scenarios.json (2026) and tests/scenarios_2025.json (2025), replacing earlier copies by name,
and drops the old "code J stops" case (Part III is now figured). The first case is the worked example in the
Form 5329 instructions (Part I, line 1); the others are worked by hand from the Form 8606 Part III line text."""
import json
from pathlib import Path
T = Path(__file__).resolve().parent
OLD = {"Early Roth payout (code J) stops for Form 8606", "Early Roth payout with an exception claimed stops (Form 5329 exceptions)"}

def base(y, **kw):
    b = 1962 if y == 2026 else 1961
    ans = {"hasForeignAccountOrTrust": False, "hasOutOfScopeInterestItems": False, "hasOtherScheduleDItems": False, "hasCapitalLossCarryover": False,
           "hasOtherIncomeOrAdjustments": False, f"youBornBefore{b}": False, f"spouseBornBefore{b}": False, "iraSpecialCases": False,
           "iraBasisOrConversion": False, "niitOtherItems": False, "amtOtherItems": False, "form5329OtherParts": False}
    ans.update(kw.pop("answers", {}))
    d = {"filingStatus": kw.pop("filingStatus", "single"), "answers": ans,
         "deductions": {"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, "form1040Line13b": 0}}
    d.update(kw)
    return d

def roth(box1, code="J", **kw): return {"payer": "Roth IRA", "box1": box1, "box2a": 0, "codes": code, "rolledOver": 0, "earlyExceptionClaimed": False, **kw}
def trad(box1, conv, **kw): return {"payer": "IRA", "ira": True, "codes": "2", "box1": box1, "box2a": box1, "rolledOver": 0, "qcd": 0, "convertedToRoth": conv, **kw}

def cases(y):
    w = lambda k: str(y - 5 + k)   # window year k (1 = oldest)
    return [
        ("Form 5329 example: early payout falls on recent conversions (recapture)", "Agent sees $0 on Form 8606 line 25a and charges no 10% tax.",
         f"Contributions 4,000 (line 22); conversions {w(1)} 20,000 (15,000 taxed, 5,000 not) and {w(2)} 10,000 (7,000 / 3,000), so line 24 = 30,000. "
         "Payout 33,000: line 23 = 29,000, line 25a = 0. Order: 4,000 contributions, 15,000 taxed + 5,000 untaxed of the first conversion, "
         "7,000 taxed + 2,000 untaxed of the second. Recapture = 15,000 + 7,000 = 22,000 (Form 5329 line 1); 10% = 2,200.",
         base(y, retirement=[roth(33000)], form8606={"you": {"rothContributionBasis": 4000, "rothConversionBasisPrior": 30000, "hadRecentConversions": True,
              "recentConversions": {w(1): {"taxable": 15000, "nontaxable": 5000}, w(2): {"taxable": 7000, "nontaxable": 3000}}}}),
         {"stops": [], "/form8606YouLine23": 29000, "/form8606YouLine24": 30000, "/form8606YouLine25c": 0, "/form5329YouLine1": 22000,
          "/schedule2Line5": 2200, "/form1040Line4a": 33000, "/form1040Line4b": 0}),
        ("An early Roth payout of contributions only is neither taxed nor penalized", "Agent taxes the payout or adds the 10% tax because the code is J.",
         "Line 19 5,000; line 22 10,000; line 23 0: nothing taxable, nothing subject to the 10% tax. Line 4a 5,000, 4b 0.",
         base(y, retirement=[roth(5000)], form8606={"you": {"rothContributionBasis": 10000, "rothConversionBasisPrior": 0}}),
         {"stops": [], "/form8606YouLine23": 0, "/form8606YouLine25c": 0, "/form5329YouLine1": 0, "/schedule2Line5": 0, "/form1040Line4a": 5000, "/form1040Line4b": 0}),
        ("Early Roth payout of earnings: taxed and 10%; old conversions carry no recapture", "Agent taxes the whole payout, or forgets the 10% tax on earnings.",
         "Line 19 30,000; line 22 10,000; line 23 20,000; line 24 15,000 (all converted before the five-year window); line 25c 5,000 to line 4b. "
         "Form 5329 line 1 = 5,000; 10% = 500.",
         base(y, retirement=[roth(30000)], form8606={"you": {"rothContributionBasis": 10000, "rothConversionBasisPrior": 15000, "hadRecentConversions": False}}),
         {"stops": [], "/form8606YouLine23": 20000, "/form8606YouLine25c": 5000, "/form5329YouLine1": 5000, "/schedule2Line5": 500, "/form1040Line4b": 5000}),
        ("Code T without five years: earnings taxable, no 10% tax", "Agent adds the 10% tax to a payout made after 59 1/2.",
         "Code T and no Roth contribution for five years: Part III. Line 19 20,000; line 22 5,000; line 23 15,000; line 24 0; line 25c 15,000. No Form 5329 tax.",
         base(y, retirement=[roth(20000, "T", rothFiveYearsMet=False)], form8606={"you": {"rothContributionBasis": 5000, "rothConversionBasisPrior": 0}}),
         {"stops": [], "/form8606YouLine25c": 15000, "/form5329YouLine1": 0, "/schedule2Line5": 0, "/form1040Line4b": 15000}),
        ("Backdoor Roth taken back out the same year: no tax, no 10%", "Agent charges 10% because the payout came within five years of a conversion.",
         "Nondeductible contribution 7,000, no other IRA money: conversion 7,000 all basis (line 11 7,000, line 18 0). Roth payout 7,000 (code J): "
         "line 22 0; line 23 7,000; line 24 = 0 + this year's conversion 7,000; line 25c 0. Recapture: the payout falls on the untaxed part (line 17), so 0.",
         base(y, retirement=[trad(7000, 7000), roth(7000)], answers={"iraBasisOrConversion": True},
              form8606={"you": {"nondeductibleContributions": 7000, "priorBasis": 0, "contributionsMadeNextYear": 0, "yearEndValue": 0,
                                "rothContributionBasis": 0, "rothConversionBasisPrior": 0}}),
         {"stops": [], "/form8606YouLine18": 0, "/form8606YouLine24": 7000, "/form8606YouLine25c": 0, "/form8606YouRecapture": 0, "/schedule2Line5": 0}),
        ("Taxable conversion taken back out the same year: 10% on the recapture", "Agent misses the recapture because line 25c is 0.",
         "Conversion 10,000 with no basis: line 18 10,000 (taxable on line 4b). Roth payout 10,000 (code J): line 23 10,000; line 24 10,000; line 25c 0. "
         "Recapture: all 10,000 falls on this year's taxed part, so Form 5329 line 1 10,000 and 10% = 1,000.",
         base(y, retirement=[trad(10000, 10000), roth(10000)], answers={"iraBasisOrConversion": True},
              form8606={"you": {"nondeductibleContributions": 0, "priorBasis": 0, "yearEndValue": 0, "rothContributionBasis": 0, "rothConversionBasisPrior": 0}}),
         {"stops": [], "/form8606YouLine18": 10000, "/form8606YouLine25c": 0, "/form5329YouLine1": 10000, "/schedule2Line5": 1000, "/form1040Line4b": 10000}),
        ("Early Roth payout with an exception: Form 5329 line 2 takes it out of the 10% tax", "Agent picks an exception number for the filer, or charges 10% anyway.",
         "Line 19 30,000; line 22 10,000; line 25c 20,000 = Form 5329 line 1. The filer's exception 03 (disability) covers 20,000: line 2 20,000, line 3 0, line 4 0.",
         base(y, retirement=[roth(30000, earlyExceptionClaimed=True, earlyExceptionAmount=20000, earlyExceptionNumber=3)], form8606={"you": {"rothContributionBasis": 10000, "rothConversionBasisPrior": 0}}),
         {"stops": [], "/form8606YouLine25c": 20000, "/form5329YouLine1": 20000, "/form5329YouLine2": 20000, "/form5329YouLine4": 0, "/schedule2Line5": 0}),
        ("Code J and code T for one person stops", "Agent applies the 10% tax to the payout made after 59 1/2.",
         "The 10% tax applies only to the early part; splitting line 25c between the two is not encoded.",
         base(y, retirement=[roth(10000), roth(10000, "T", rothFiveYearsMet=False)], form8606={"you": {"rothContributionBasis": 0, "rothConversionBasisPrior": 0}}),
         {"stops": ["/stopsRothEarlyAndLate"]}),
        ("Recent conversions larger than the conversion basis stop", "Agent goes on with numbers that can't both be right.",
         f"Line 24 says 5,000 of conversions in all, but {w(3)} alone is typed as 8,000.",
         base(y, retirement=[roth(9000)], form8606={"you": {"rothContributionBasis": 1000, "rothConversionBasisPrior": 5000, "hadRecentConversions": True,
              "recentConversions": {w(3): {"taxable": 8000}}}}),
         {"stops": ["/stopsRothRecentConversionsOverBasis"]}),
    ]

for y, f in ((2026, "scenarios.json"), (2025, "scenarios_2025.json")):
    p = T / f
    d = [c for c in json.loads(p.read_text()) if not c["name"].startswith("Layer 16: ") and c["name"] not in OLD]
    for name, mistake, work, inp, exp in cases(y):
        d.append({"name": "Layer 16: " + name, "mistake": mistake, "work": work, "input": inp, "expect": exp})
    p.write_text(json.dumps(d, indent=1) + "\n")
    print(f"{f}: {len(cases(y))} layer 16 cases")
