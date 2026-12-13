#!/usr/bin/env python3
"""Layer 14 hand cases (net investment income tax, Form 8960; alternative minimum tax, Form 6251) for both years.
Writes them into tests/scenarios.json (2026) and tests/scenarios_2025.json (2025), replacing earlier copies by name.
The numbers were worked by hand from the form text (arithmetic in each case's 'work'); the regular tax (Form 1040
line 16) comes from the Tax Computation Worksheet or the QDCGT worksheet, also worked by hand."""
import json
from pathlib import Path
T = Path(__file__).resolve().parent

def w2(x, spouse=False): return {"employer": "E", "box1": x, "isSpouse": spouse}

def base(y, **kw):
    ans = {"hasForeignAccountOrTrust": False, "hasOutOfScopeInterestItems": False, "hasOtherScheduleDItems": False, "hasCapitalLossCarryover": False,
           "hasOtherIncomeOrAdjustments": False, f"youBornBefore{1962 if y == 2026 else 1961}": False, f"spouseBornBefore{1962 if y == 2026 else 1961}": False,
           "otherIncomeIncludesEarnedIncome": False, "eicFilerConditions": False, "eicQualifyingChildOfAnother": False, "eicChildlessAgeHome": False,
           "hasUnreportedWashSale": False, "anyEmployerStockSales": False}
    ans.update(kw.pop("answers", {}))
    d = {"filingStatus": kw.pop("filingStatus", "single"), "answers": ans,
         "deductions": {"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, "hasExcludedForeignIncome": False, **kw.pop("deductions", {})}}
    if d["filingStatus"] == "mfs": d["deductions"]["spouseItemizes"] = False
    d.update(kw)
    return d

def iso(shares, price, fmv, sold=False): return {"shares": shares, "exercisePrice": price, "fmvAtExercise": fmv, "soldSameYear": sold, "vestedAtExercise": True}
def lt_sale(gain): return {"form": "1099b", "term": "long", "proceeds": 100000 + gain, "basis": 100000, "basisReportedToIrs": True}
NO = {"niitOtherItems": False, "amtOtherItems": False}

def cases(y):
    if y == 2026:
        return [
        ("ISO spread is an AMT adjustment, but the exemption covers it (IRS example lot)", "Agent says any ISO exercise means AMT.",
         "TI 133,900; tax 24,734. 1b 133,900; 2a 16,100; 2i 100 x (25 - 10) = 1,500; AMTI 151,500; exemption 90,100; line 6 61,400 x 26% = 15,964 < 24,734.",
         base(y, w2s=[w2(150000)], iso=[iso(100, 10, 25)], answers=NO),
         {"stops": [], "f6251.1a": 16100, "f6251.1b": 133900, "f6251.2a": 16100, "f6251.2i": 1500, "f6251.4": 151500, "f6251.5": 90100, "f6251.6": 61400,
          "f6251.7": 15964, "f6251.10": 24734, "/form6251Line11": 0, "/form1040Line17": 0, "iso.0.amtBasis": 2500}),
        ("ISO exercise triggers AMT for joint itemizers; a lot sold the same year adds nothing", "Agent adds the spread of shares sold in the same year, or forgets the AMT.",
         "Taxes 30,000 + mortgage interest 20,000 = 50,000. TI 250,000; tax 35,932 + 24% x 38,600 = 45,196. 2i 500 x 200 = 100,000. AMTI 380,000; exemption 140,200; "
         "line 6 239,800 x 26% = 62,348. AMT 17,152.",
         base(y, filingStatus="mfj", w2s=[w2(300000)], iso=[iso(500, 20, 220), iso(100, 20, 220, sold=True)], answers=NO,
              deductions={"stateLocalIncomeOrSalesTax": 30000, "mortgageSpecialSituations": False}, mortgages=[{"lender": "L", "box1": 20000, "box2": 400000}]),
         {"stops": [], "f6251.1b": 250000, "f6251.2a": 30000, "f6251.2i": 100000, "f6251.4": 380000, "f6251.5": 140200, "f6251.6": 239800, "f6251.7": 62348,
          "f6251.10": 45196, "/form6251Line11": 17152, "/schedule2Line2": 17152, "/form1040Line17": 17152, "/form1040Line18": 62348, "/schedule2Line6": 0,
          "flags": ["/flagsAmtCreditLater"]}),
        ("ISO AMT at 28%, AMTI exactly at the exemption phase-out start", "Agent phases out the exemption at $500,000 instead of above it.",
         "TI 183,900; tax 36,734. AMTI 183,900 + 16,100 + 300,000 = 500,000 (not over 500,000: full 90,100). Line 6 409,900 x 28% - 4,890 = 109,882. AMT 73,148.",
         base(y, w2s=[w2(200000)], iso=[iso(3000, 50, 150)], answers=NO),
         {"stops": [], "f6251.2i": 300000, "f6251.4": 500000, "f6251.5": 90100, "f6251.6": 409900, "f6251.7": 109882, "/form6251Line11": 73148,
          "flags": ["/flagsAmtConsiderItemizing", "/flagsAmtCreditLater"]}),
        ("NIIT is 3.8% of the smaller of investment income or MAGI over $200,000", "Agent taxes all investment income, or uses AGI instead of the excess.",
         "Wages 180,000 + interest 10,000 + dividends 30,000 + long-term gain 40,000 = AGI 260,000. Line 8 80,000; line 15 60,000; NIIT 3.8% x 60,000 = 2,280. "
         "AMT Part III: line 13 65,000; line 17 104,900 x 26% = 27,274; 15% on 65,000 = 9,750; line 38 37,024 < regular tax, so no AMT.",
         base(y, w2s=[w2(180000)], interest=[{"payer": "Bank", "box1": 10000}], dividends=[{"payer": "Fund", "box1a": 30000, "box1b": 25000, "holdingPeriodMet": True}],
              sales=[lt_sale(40000)], answers=NO),
         {"stops": [], "f8960.1": 10000, "f8960.2": 30000, "f8960.5a": 40000, "/form8960Line8": 80000, "/form8960Line12": 80000, "f8960.13": 260000,
          "f8960.14": 200000, "/form8960Line15": 60000, "f8960.16": 60000, "/form8960Line17": 2280, "/schedule2Line6": 2280,
          "f6251.13": 65000, "f6251.17": 104900, "f6251.18": 27274, "f6251.20": 178900, "f6251.31": 9750, "f6251.38": 37024, "/form6251Line11": 0}),
        ("NIIT counts the $3,000 capital loss on line 5a", "Agent leaves the capital loss out of net investment income.",
         "Line 5a -3,000; line 8 = 5,000 + 5,000 - 3,000 = 7,000; MAGI 307,000 - 250,000 = 57,000; NIIT 3.8% x 7,000 = 266.",
         base(y, filingStatus="mfj", w2s=[w2(300000)], interest=[{"payer": "Bank", "box1": 5000}],
              dividends=[{"payer": "Fund", "box1a": 5000, "box1b": 5000, "holdingPeriodMet": True}], sales=[lt_sale(-10000)], answers=NO),
         {"stops": [], "f8960.5a": -3000, "/form8960Line8": 7000, "/form8960Line15": 57000, "/form8960Line17": 266, "/schedule2Line6": 266, "/form6251Line11": 0}),
        ("Married filing separately: AMTI over $640,200 gets the line 4 addition", "Agent misses the MFS addition to AMTI.",
         "AMTI before the addition 383,900 + 16,100 + 400,000 = 800,000; 50% x (800,000 - 640,200) = 79,900, capped at 70,100: line 4 870,100; exemption 0. "
         "Line 6 870,100 x 28% - 2,445 = 241,183. Regular tax 35% x 383,900 - 31,230.75 = 103,134. AMT 138,049.",
         base(y, filingStatus="mfs", w2s=[w2(400000)], iso=[iso(4000, 25, 125)], answers=NO),
         {"stops": [], "f6251.4": 870100, "f6251.5": 0, "f6251.6": 870100, "f6251.7": 241183, "/form6251Line11": 138049}),
        ("The senior deduction is added back for the AMT; private activity bond interest counts", "Agent keeps the senior deduction for the AMT or skips box 9.",
         "Age 66: standard deduction 16,100 + 2,050 = 18,150; senior deduction 6,000 - 6% x 15,000 = 5,100; line 14 23,250. 1a 18,150; 1b 71,850; 2a 18,150; "
         "2g 5,000; 2i 100 x 7 = 700; AMTI 95,700; line 6 5,600 x 26% = 1,456, below the regular tax.",
         base(y, w2s=[w2(90000)], interest=[{"payer": "Muni", "box8": 5000, "box9": 5000}], iso=[iso(100, 9, 16)],
              answers={"youBornBefore1962": True, "schedule1AValidSsn": True, **NO}, deductions={"agedBlindBoxes": 1}),
         {"stops": [], "/schedule1ALine43": 5100, "f6251.1a": 18150, "f6251.1b": 71850, "f6251.2a": 18150, "f6251.2g": 5000, "f6251.2i": 700,
          "f6251.4": 95700, "f6251.6": 5600, "f6251.7": 1456, "/form6251Line11": 0}),
        ("AMT Part III keeps the 15% rate on dividends and capital gain distributions; NIIT too", "Agent taxes qualified dividends at 28% for the AMT.",
         "HOH, wages 250,000, dividends 20,000 (all qualified), capital gain distributions 10,000: AGI 280,000; TI 255,850; regular tax 51,419. "
         "AMTI 530,000; exemption 90,100 - 50% x 30,000 = 75,100; line 6 454,900. Part III: line 18 424,900 x 28% - 4,890 = 114,082; 15% x 30,000 = 4,500; "
         "line 38 118,582 < line 39 122,482. AMT 118,582 - 51,419 = 67,163. NIIT 3.8% x 30,000 = 1,140.",
         base(y, filingStatus="hoh", w2s=[w2(250000)], dividends=[{"payer": "Fund", "box1a": 20000, "box1b": 20000, "box2a": 10000, "holdingPeriodMet": True}],
              iso=[iso(2500, 40, 140)], answers=NO),
         {"stops": [], "f6251.4": 530000, "f6251.5": 75100, "f6251.6": 454900, "f6251.13": 30000, "f6251.18": 114082, "f6251.20": 225850, "f6251.31": 4500,
          "f6251.38": 118582, "f6251.39": 122482, "f6251.7": 118582, "/form1040Line16": 51419, "/form6251Line11": 67163, "/form8960Line8": 30000,
          "/form8960Line15": 80000, "/form8960Line17": 1140}),
        ("A large long-term gain can cause AMT through the exemption phase-out", "Agent assumes long-term gains never cause AMT.",
         "MFJ wages 400,000, long-term gain 700,000: AGI 1,100,000; NIIT 3.8% x 700,000 = 26,600. Exemption 140,200 - 50% x 100,000 = 90,200; line 6 1,009,800. "
         "Part III: line 18 309,800 x 28% - 4,890 = 81,854; 15% x 245,900 = 36,885; 20% x 454,100 = 90,820; line 38 209,559. AMT 209,559 - 201,173 = 8,386.",
         base(y, filingStatus="mfj", w2s=[w2(400000)], sales=[lt_sale(700000)], answers=NO),
         {"stops": [], "f8960.5a": 700000, "/form8960Line12": 700000, "/form8960Line15": 850000, "/form8960Line17": 26600, "f6251.5": 90200, "f6251.6": 1009800,
          "f6251.18": 81854, "f6251.29": 245900, "f6251.31": 36885, "f6251.33": 454100, "f6251.34": 90820, "f6251.38": 209559, "f6251.39": 277854,
          "/form1040Line16": 201173, "/form6251Line11": 8386}),
        ("NIIT other items: a K-1 or rental above the threshold stops", "Agent figures NIIT from interest and dividends while ignoring rental or K-1 income.",
         "AGI 260,000 is over 200,000, so the filer is asked; yes stops.",
         base(y, w2s=[w2(250000)], interest=[{"payer": "Bank", "box1": 10000}], answers={"niitOtherItems": True}),
         {"stops": ["/stopsNiitOtherItems"]}),
        ("AMT other-items question is asked for a filer with sales and AMTI over the exemption", "Agent ignores a sale of ISO shares exercised in an earlier year.",
         "Sales on Schedule D and line 6 over zero: the AMT question is asked.",
         base(y, w2s=[w2(150000)], sales=[lt_sale(5000)]),
         {"questions": ["answers.amtOtherItems"]}),
        ("Unvested ISO shares at exercise stop", "Agent uses Form 3921 box 4 for an early exercise of unvested shares.",
         "Early exercise: the AMT amount uses the value at vesting (or a 30-day election).",
         base(y, w2s=[w2(150000)], iso=[{**iso(100, 10, 25), "vestedAtExercise": False}]),
         {"stops": ["/stopsIsoNotVested"]}),
        ("Typed taxable income: AMT is not figured and the flag says to check it", "Agent reports no AMT without figuring it.",
         "Other income with no AGI typed, and taxable income typed: Form 1040 line 14 is unknown, so line 17 is 0 with a flag.",
         base(y, w2s=[w2(150000)], interest=[{"payer": "Muni", "box8": 5000, "box9": 5000}], answers={"taxableIncome": 120000, "hasOtherIncomeOrAdjustments": True}),
         {"/form1040Line17": 0, "flags": ["/flagsCheckAmt"]}),
        ]
    return [
        ("ISO AMT at 28% (2025 amounts)", "Agent uses the 2026 exemption or breakpoint for 2025.",
         "TI 184,250; regular tax 37,067. AMTI 184,250 + 15,750 + 150,000 = 350,000; exemption 88,100; line 6 261,900 > 239,100: 28% - 4,782 = 68,550. AMT 31,483.",
         base(y, w2s=[w2(200000)], iso=[iso(1500, 10, 110)], answers=NO),
         {"stops": [], "f6251.4": 350000, "f6251.5": 88100, "f6251.6": 261900, "f6251.7": 68550, "/form6251Line11": 31483, "/form1040Line17": 31483}),
        ("2025 exemption phases out at 25% from $1,252,700 joint", "Agent applies the 2026 50% phase-out rate to 2025.",
         "TI 668,500; regular tax 173,070. AMTI 1,400,000; exemption 137,000 - 25% x 147,300 = 100,175; line 6 1,299,825 x 28% - 4,782 = 359,169. AMT 186,099.",
         base(y, filingStatus="mfj", w2s=[w2(700000)], iso=[iso(7000, 0, 100)], answers=NO),
         {"stops": [], "f6251.4": 1400000, "f6251.5": 100175, "f6251.6": 1299825, "f6251.7": 359169, "/form6251Line11": 186099}),
        ("2025 NIIT goes on Schedule 2 line 12", "Agent uses the 2026 Schedule 2 line number for 2025.",
         "Wages 250,000 + interest 10,000: AGI 260,000; NIIT 3.8% x 10,000 = 380.",
         base(y, w2s=[w2(250000)], interest=[{"payer": "Bank", "box1": 10000}], answers=NO),
         {"stops": [], "/form8960Line17": 380, "/schedule2Line6": 380, "labels": {"/schedule2Line6": "Schedule 2 line 12"}}),
    ]

for y, f in ((2026, "scenarios.json"), (2025, "scenarios_2025.json")):
    p = T / f
    d = [c for c in json.loads(p.read_text()) if not c["name"].startswith("Layer 14: ")]
    for name, mistake, work, inp, exp in cases(y):
        if inp["deductions"].get("canBeClaimedAsDependent", False) is None: inp["deductions"].pop("canBeClaimedAsDependent")
        d.append({"name": "Layer 14: " + name, "mistake": mistake, "work": work, "input": inp, "expect": exp})
    p.write_text(json.dumps(d, indent=1) + "\n")
    print(f"{f}: {len(cases(y))} layer 14 cases")
