#!/usr/bin/env python3
"""Layer 13 hand cases (QBI deduction, Form 8995) for both years. Writes them into tests/scenarios.json (2026) and
tests/scenarios_2025.json (2025), replacing earlier copies by name. Every number was worked by hand from the form text:

  Schedule C profit 40,000: SE 40,000 x 0.9235 = 36,940; 12.4% = 4,581, 2.9% = 1,071, SE tax 5,652, half 2,826.
  Schedule C profit 20,000: 18,470; 2,290 + 536 = 2,826, half 1,413.
  Schedule C profit  1,500:  1,385.25; 172 + 40 = 212, half 106.
Standard deduction, single: 16,100 (2026), 15,750 (2025)."""
import json
from pathlib import Path
T = Path(__file__).resolve().parent
W2 = {"employer": "E", "box1": 60000, "box2": 6000, "box3": 60000, "box4": 3720, "box5": 60000, "box6": 870}

def base(y, **kw):
    ans = {"hasForeignAccountOrTrust": False, "hasOutOfScopeInterestItems": False, "hasOtherScheduleDItems": False, "hasCapitalLossCarryover": False,
           "hasOtherIncomeOrAdjustments": False, f"youBornBefore{1962 if y == 2026 else 1961}": False, "deferralsOverLimitAreCatchUp": True,
           "otherIncomeIncludesEarnedIncome": False, "eicFilerConditions": False, "eicQualifyingChildOfAnother": False, "eicChildlessAgeHome": False,
           "qbiOtherSources": False, "qbiHasCarryforward": False}
    ans.update(kw.pop("answers", {}))
    d = {"filingStatus": kw.pop("filingStatus", "single"), "w2s": kw.pop("w2s", [W2]), "answers": ans,
         "deductions": {"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, **kw.pop("deductions", {})}}
    d.update(kw)
    return d

def biz(profit, **kw):
    b = {"name": kw.pop("name", "Shop"), "forProfit": True, "specialCases": False}
    if profit >= 0: b["grossReceipts"] = profit
    else: b.update(grossReceipts=1000, otherExpenses=1000 - profit, materiallyParticipated=True, allAtRisk=True)
    b.update(kw); return b

def cases(y):
    STD = 16100 if y == 2026 else 15750
    typed = "form1040Line13b" if y == 2026 else "qbiDeduction"
    out = [
        ("QBI: 20% of Schedule C profit after the SE tax deduction", "Agent takes 20% of the full Schedule C profit, ignoring the SE tax deduction.",
         base(y, businesses=[biz(20000)]),
         {"stops": [], "/form8995Line2": 18587, "/form8995Line5": 3717, "/form8995Line11": 78587 - STD, "/form1040Line13b": 3717,
          "/form1040Line15": 78587 - STD - 3717, "f8995row.0": 18587}),
        ("QBI: limited to 20% of taxable income before it", "Agent gives 20% of QBI even though taxable income is smaller.",
         base(y, w2s=[], businesses=[biz(40000)]),
         {"stops": [], "/form8995Line5": 7435, "/form8995Line11": 37174 - STD, "/form8995Line14": round((37174 - STD) * 0.2), "/form1040Line13b": round((37174 - STD) * 0.2)}),
        ("QBI: qualified dividends come out of the income limit", "Agent uses taxable income without subtracting qualified dividends (line 12).",
         base(y, w2s=[], businesses=[biz(40000)], dividends=[{"payer": "Fund", "box1a": 10000, "box1b": 10000, "holdingPeriodMet": True}]),
         {"stops": [], "/form8995Line11": 47174 - STD, "/form8995Line12": 10000, "/form8995Line13": 37174 - STD, "/form1040Line13b": round((37174 - STD) * 0.2)}),
        ("QBI: REIT dividends (1099-DIV box 5) held more than 45 days get 20%", "Agent misses section 199A dividends, or counts them when held 45 days or less.",
         base(y, dividends=[{"payer": "REIT fund", "box1a": 1000, "box5": 1000, "box5HeldOver45Days": True}]),
         {"stops": [], "/form8995Line6": 1000, "/form8995Line9": 200, "/form1040Line13b": 200}),
        ("QBI: box 5 shares held 45 days or less don't count", "Agent takes 20% of box 5 without the holding test.",
         base(y, dividends=[{"payer": "REIT fund", "box1a": 1000, "box5": 1000, "box5HeldOver45Days": False}]),
         {"stops": [], "/form8995Line6": 0, "/form1040Line13b": 0}),
        ("QBI: box 5 asks the holding question", "Agent assumes the holding period.",
         base(y, dividends=[{"payer": "REIT fund", "box1a": 1000, "box5": 1000}]),
         {"questions": ["dividends[0].box5HeldOver45Days"]}),
        ("QBI: last year's loss carryforward reduces this year's QBI", "Agent forgets the prior-year QBI loss on line 3.",
         base(y, businesses=[biz(20000)], answers={"qbiHasCarryforward": True, "qbiLossCarryforward": 5000, "qbiReitLossCarryforward": 0}),
         {"stops": [], "/form8995Line3": -5000, "/form8995Line4": 13587, "/form1040Line13b": 2717, "/form8995Line18": 0}),
        ("QBI: a carryforward bigger than this year's QBI carries on", "Agent drops the unused part of the loss or (2026) gives the $400 minimum although the carryforward leaves active QBI under $1,000.",
         base(y, businesses=[biz(20000, materiallyParticipated=True)], answers={"qbiHasCarryforward": True, "qbiLossCarryforward": 25000, "qbiReitLossCarryforward": 0}),
         {"stops": [], "/form8995Line4": 0, "/form1040Line13b": 0, "/form8995Line18": -6413, "flags": ["/flagsQbiCarryforward"] + (["/flagsQbiMinimumCarryforward"] if y == 2026 else []),
          "labels": {"/form8995Line18": "line 16" if y == 2025 else "line 18"}}),
        ("QBI: a business loss nets against the profitable one", "Agent takes 20% of the profitable business alone.",
         base(y, businesses=[biz(30000), biz(-10000, name="Side")]),
         {"stops": [], "/form8995Line2": 18587, "f8995row.0": 28587, "f8995row.1": -10000, "/form1040Line13b": 3717}),
        ("QBI: health insurance and SEP amounts for the business reduce QBI", "Agent reduces QBI only by the SE tax deduction.",
         base(y, businesses=[biz(20000, qbiOtherAdjustments=3000)], answers={"hasOtherIncomeOrAdjustments": True, "schedule1AOtherItems": False}, deductions={"adjustedGrossIncome": 75587}),
         {"stops": [], "/form8995Line2": 15587, "/form1040Line13b": 3117, "flags": ["/flagsAgiTyped"]}),
        ("QBI: other adjustments are asked per business", "Agent forgets that Schedule 1 lines 16-17 belong to the business.",
         base(y, businesses=[biz(20000)], answers={"hasOtherIncomeOrAdjustments": True, "schedule1AOtherItems": False}, deductions={"adjustedGrossIncome": 75587}),
         {"questions": ["businesses[0].qbiOtherAdjustments"]}),
        ("QBI: K-1 or other sources mean line 13b is typed", "Agent figures Form 8995 from Schedule C alone when a K-1 also has QBI.",
         base(y, businesses=[biz(20000)], answers={"qbiOtherSources": True}, deductions={typed: 5000}),
         {"/form1040Line13b": 5000, "/form8995Computed": False, "flags": ["/flagsQbiTyped"]}),
        ("QBI: above the Form 8995 threshold the deduction is typed", "Agent uses Form 8995 above the threshold, skipping the wage and SSTB limits of Form 8995-A.",
         base(y, w2s=[{**W2, "box1": 300000, "box3": 176100 if y == 2026 else 176100, "box5": 300000}], businesses=[biz(20000)]),
         {"questions": ["deductions." + typed], "/form8995Computed": False}),
        ("QBI: wages alone above the threshold give 0, not a typed amount", "Agent asks for (or types) a QBI deduction for a wage earner.",
         base(y, w2s=[{**W2, "box1": 300000, "box3": 176100, "box5": 300000}], deductions={typed: 9000}),
         {"stops": [], "questions": [], "/form1040Line13b": 0, "/form8995Computed": False}),
        ("QBI: only Schedule C and K-1 questions when there is business income", "Agent asks about K-1s with wages only.",
         base(y, answers={"qbiOtherSources": None, "qbiHasCarryforward": None}), {"stops": [], "questions": [], "/form1040Line13b": 0}),
    ]
    if y == 2026:
        out += [
            ("QBI: the 2026 $400 minimum beats a small 20% deduction", "Agent misses the new $400 minimum for active businesses (line 16).",
             base(y, w2s=[{**W2, "box1": 40000, "box3": 40000, "box5": 40000}], businesses=[biz(1500, materiallyParticipated=True)]),
             {"stops": [], "/form8995Line15": 279, "/form8995Line16": 400, "/form8995Line17": 400, "/form1040Line13b": 400}),
            ("QBI: no $400 minimum without material participation", "Agent gives the minimum for a passive business.",
             base(y, w2s=[{**W2, "box1": 40000, "box3": 40000, "box5": 40000}], businesses=[biz(1500, materiallyParticipated=False)]),
             {"stops": [], "/form8995Line16": 0, "/form1040Line13b": 279}),
            ("QBI: participation is asked only when the minimum could matter", "Agent skips the participation question.",
             base(y, w2s=[{**W2, "box1": 40000, "box3": 40000, "box5": 40000}], businesses=[biz(1500)]),
             {"questions": ["businesses[0].materiallyParticipated"]}),
        ]
    else:
        out += [("QBI: no $400 minimum in 2025", "Agent applies 2026's new minimum to a 2025 return.",
                 base(y, w2s=[{**W2, "box1": 40000, "box3": 40000, "box5": 40000}], businesses=[biz(1500, materiallyParticipated=True)]),
                 {"stops": [], "/form8995Line15": 279, "/form1040Line13b": 279, "labels": {"/form1040Line13b": "line 13a"}})]
    for _, _, i, _ in out:   # None = leave the answer out
        i["answers"] = {k: v for k, v in i["answers"].items() if v is not None}
    return [{"name": f"Layer 13: {n}", "mistake": m, "input": i, "expect": e} for n, m, i, e in out]

for y, f in ((2026, "scenarios.json"), (2025, "scenarios_2025.json")):
    p = T / f
    d = [c for c in json.loads(p.read_text()) if not c["name"].startswith("Layer 13: ")]
    d += cases(y)
    p.write_text(json.dumps(d, indent=1) + "\n")
    print(f, len(d))
