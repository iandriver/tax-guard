#!/usr/bin/env python3
"""Layers 17-19 hand cases (Form 8801, Form 5329, Schedule E with Form 8582) for both years.
Writes them into tests/scenarios.json (2026) and tests/scenarios_2025.json (2025), replacing earlier copies by name,
and drops the old cases that expected a stop where these forms are now figured. Every number in the `work` text was
worked by hand from the form lines (the Form 8801 amounts are LAST year's: 2025 for a 2026 return, 2024 for 2025)."""
import json
from pathlib import Path
T = Path(__file__).resolve().parent
OLD = {"Early payout with an exception stops (Form 5329)", "SIMPLE IRA in its first two years (code S) stops"}


def base(y, **kw):
    b = 1962 if y == 2026 else 1961
    ans = {"hasForeignAccountOrTrust": False, "hasOutOfScopeInterestItems": False, "hasOtherScheduleDItems": False, "hasCapitalLossCarryover": False,
           "hasOtherIncomeOrAdjustments": False, f"youBornBefore{b}": False, f"spouseBornBefore{b}": False, "iraSpecialCases": False,
           "iraBasisOrConversion": False, "niitOtherItems": False, "amtOtherItems": False, "rentalSpecialCases": False, "form5329OtherParts": False}
    ans.update(kw.pop("answers", {}))
    d = {"filingStatus": kw.pop("filingStatus", "single"), "answers": ans,
         "deductions": {"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, "form1040Line13b": 0}}
    d.update(kw)
    return d


def w2(wages):   # withholding and FICA boxes that pass the input checks
    return {"employer": "E", "box1": wages, "box2": round(wages * 0.15), "box3": min(wages, 176100), "box4": round(min(wages, 176100) * 0.062, 2),
            "box5": wages, "box6": round(wages * 0.0145, 2)}


def ira(box1, code="1", **kw): return {"payer": "IRA", "ira": True, "codes": code, "box1": box1, "box2a": box1, "rolledOver": 0, "qcd": 0, **kw}
def rental(**kw): return {"propertyType": "single_family", "fairRentalDays": 365, "personalUseDays": 0, "activelyParticipated": True, "allAtRisk": True, **kw}


def cases(y):
    Y26 = y == 2026
    prior2a = 15750 if Y26 else 14600            # last year's standard deduction, single
    ex = 88100 if Y26 else 85700                 # last year's AMT exemption, single (Form 8801 line 5)
    l10 = 200000 + prior2a - ex                  # line 10 = line 4 - line 9
    l11 = round(l10 * 0.26)                      # under last year's 26% break point
    prior = {"priorFilingStatus": "single", "prior6251Line1": 200000, "prior6251Line2a": prior2a, "prior6251Line10": 37000, "prior6251Line11": 8000,
             "priorCarryforward": 1000, "specialCases": False}
    # this year: W-2 150,000, standard deduction, single
    ti = 150000 - (16100 if Y26 else 15750)
    tax = round(ti * 0.24 - (7402 if Y26 else 7153))           # Form 1040 line 16 (tax computation worksheet, 24% row)
    tmt = round((150000 - (90100 if Y26 else 88100)) * 0.26)   # Form 6251 line 9: AMTI 150,000 less this year's exemption
    room = tax - tmt
    credit = min(9000, room)
    q4, q5 = 20000, l10 - 20000
    l32 = l10 - q4
    zero_max, fifteen_max = (48350, 533400) if Y26 else (47025, 518900)
    l45 = min(q4, fifteen_max - q5)
    l53 = round(l32 * 0.26) + round(l45 * 0.15)
    out = [
        ("Form 8801: AMT from last year's ISO exercise comes back as a credit", "Agent never asks about last year's AMT, or credits all of it.",
         f"Line 1 200,000; line 2 {prior2a:,} (last year's standard deduction); line 4 {200000 + prior2a:,}; exemption {ex:,} (no phase-out); line 10 {l10:,}; "
         f"line 11 26% = {l11:,}; line 14 37,000 is larger, so line 15 = 0 (none of last year's AMT came from exclusion items). Line 18 8,000 + carryforward "
         f"1,000 = line 21 9,000. This year: tax {tax:,}, tentative minimum tax {tmt:,}, room {room:,}; credit = {credit:,}, carried forward {9000 - credit:,}.",
         base(y, w2s=[w2(150000)], amtCredit=prior),
         {"stops": [], "/form8801Line4": 200000 + prior2a, "/form8801Line10": l10, "/form8801Line11": l11, "/form8801Line15": 0, "/form8801Line21": 9000,
          "/form1040Line16": tax, "/form6251Line9": tmt, "/form8801Line24": room, "/form8801Line25": credit, "/form8801Line26": 9000 - credit,
          "/schedule3Line6b": credit, "/form1040Line22": tax - credit}),
        ("Form 8801 Part III: last year's capital gain rates", "Agent uses 26% on all of line 10 when last year had qualified dividends.",
         f"QDCGT line 4 20,000, line 5 {q5:,}. Line 32 {l32:,} at 26% = {round(l32 * .26):,}; 0% room {zero_max:,} - {q5:,} = 0; "
         f"15% on {l45:,} = {round(l45 * .15):,}; line 53 {l53:,} < line 54 {l11:,}, so line 11 = {l53:,}.",
         base(y, w2s=[w2(150000)], amtCredit={**prior, "priorQdcgtLine4": q4, "priorQdcgtLine5": q5}),
         {"stops": [], "/form8801Line32": l32, "/form8801Line45": l45, "/form8801Line53": l53, "/form8801Line54": l11, "/form8801Line11": l53}),
        ("Form 8801: AMT again this year leaves no room; the whole credit carries forward", "Agent takes the credit in a year the filer owes AMT.",
         "A 200,000 ISO spread this year puts the tentative minimum tax above the regular tax: line 24 = 0, line 25 = 0, line 26 = line 21 = 9,000.",
         base(y, w2s=[w2(150000)], amtCredit=prior, iso=[{"shares": 1000, "exercisePrice": 10, "fmvAtExercise": 210, "soldSameYear": False, "vestedAtExercise": True}],
              answers={"amtOtherItems": False}),
         {"stops": [], "/form8801Line24": 0, "/form8801Line25": 0, "/form8801Line26": 9000, "flags": ["/flagsAmtCreditNoRoomThisYear", "/flagsAmtCreditCarryforward"]}),
        ("Form 8801 with a prior-year special case stops", "Agent figures the credit after selling ISO shares whose AMT basis differs.",
         "specialCases yes (for example a net operating loss or AMT capital gains that differed).",
         base(y, w2s=[w2(150000)], amtCredit={**prior, "specialCases": True}), {"stops": ["/stopsForm8801SpecialCase"]}),
        # ---- Form 5329
        ("Form 5329: early IRA payout with a medical-cost exception", "Agent drops the 10% tax on all of it, or on none of it.",
         "Line 1 20,000 (code 1, taxable); exception 05 covers 8,000 (line 2); line 3 12,000; line 4 10% = 1,200 on Schedule 2.",
         base(y, retirement=[ira(20000, earlyExceptionClaimed=True, earlyExceptionAmount=8000, earlyExceptionNumber=5)]),
         {"stops": [], "/form5329YouLine1": 20000, "/form5329YouLine2": 8000, "/form5329YouLine3": 12000, "/form5329YouLine4": 1200, "/schedule2Line5": 1200}),
        ("Form 5329: SIMPLE IRA in its first two years is 25%", "Agent uses 10% instead of 25%.",
         "Code S, 5,000 taxable, no exception: line 3 5,000, all of it SIMPLE: 10% + 15% = 1,250.",
         base(y, retirement=[ira(5000, "S", earlyExceptionClaimed=False)]), {"stops": [], "/form5329YouLine1": 5000, "/form5329YouLine4": 1250, "/schedule2Line5": 1250}),
        ("Form 5329: exception 01 doesn't apply to an IRA", "Agent uses the age-55 separation exception on an IRA payout.",
         "Exception 01 is for workplace plans only.",
         base(y, retirement=[ira(20000, earlyExceptionClaimed=True, earlyExceptionAmount=20000, earlyExceptionNumber=1)]), {"stops": ["/stopsForm5329ExceptionNotForIra"]}),
    ]
    # Roth contributions: income at or over the top of the range = no Roth contribution allowed
    top = 170000
    out.append(("Form 5329: Roth contribution with income over the limit owes 6% a year", "Agent lets a high earner contribute to a Roth IRA directly.",
                f"Modified AGI {top:,} is at or above the end of the range, so the Roth limit is 0: all 7,500 is excess; 6% of 7,500 = 450.",
                base(y, w2s=[w2(top)], form5329={"you": {"rothContributions": 7500, "age50": False, "taxableCompensation": top, "rothValue": 9000}}),
                {"stops": [], "/form5329YouRothLimit": 0, "/form5329YouLine23": 7500, "/form5329YouLine25": 450,
                 ("/schedule2Line18" if Y26 else "/schedule2Line5"): 450}))
    # inside the phase-out range
    lim, start = (7500, 153000) if Y26 else (7000, 150000)
    magi = 160000
    r1000 = round((magi - start) / 15000 * 1000 + 1e-9)
    l7 = lim * r1000 / 1000
    l8 = -(-(lim - l7) // 10) * 10
    exc = lim - l8
    out.append(("Form 5329: Roth limit cut inside the income range (Worksheet 2-2)", "Agent allows the full Roth contribution, or none.",
                f"Line 3 {magi - start:,} / 15,000 = {r1000 / 1000:.3f}; line 7 {lim:,} x that = {l7:,.2f}; line 8 rounded up to $10 = {l8:,}. "
                f"Contributed {lim:,}: excess {exc:,}; 6% = {exc * 0.06:,.2f}.",
                base(y, w2s=[w2(magi)], form5329={"you": {"rothContributions": lim, "age50": False, "taxableCompensation": magi, "rothValue": 20000}}),
                {"stops": [], "/form5329YouRothWsLine5Times1000": r1000, "/form5329YouRothLimit": l8, "/form5329YouLine23": exc, "/form5329YouLine25": round(exc * 0.06, 2)}))
    out += [
        ("Form 5329: missed required minimum distribution is 25% of the shortfall", "Agent says a missed RMD costs 50% (the old rate) or nothing.",
         "Required 10,000, taken 4,000: shortfall 6,000 x 25% = 1,500 (line 54b, line 55).",
         base(y, w2s=[w2(40000)], form5329={"you": {"rmdRequired": 10000, "rmdTaken": 4000, "rmdCorrected": False, "rmdWaiver": False}}),
         {"stops": [], "/form5329YouLine54b": 1500, "/form5329YouLine55": 1500, ("/schedule2Line18" if Y26 else "/schedule2Line5"): 1500}),
        ("Form 5329: missed RMD fixed in the correction window is 10%", "Agent charges 25% after the filer fixed it in time.",
         "Same shortfall taken out in the correction window: 6,000 x 10% = 600 (line 54a).",
         base(y, w2s=[w2(40000)], form5329={"you": {"rmdRequired": 10000, "rmdTaken": 4000, "rmdCorrected": True, "rmdWaiver": False}}),
         {"stops": [], "/form5329YouLine54a": 600, "/form5329YouLine55": 600}),
        # ---- Schedule E and Form 8582
        ("Schedule E: a rental with a profit goes on Schedule 1 line 5", "Agent leaves out depreciation or puts rent on line 8z.",
         "Rents 24,000; expenses 9,000 + 3,000 + 1,200 + 800 + 7,000 depreciation = 21,000; line 21 3,000 = line 26 = Schedule 1 line 5. AGI 83,000.",
         base(y, w2s=[w2(80000)], rentals=[rental(rents=24000, mortgageInterest=9000, taxes=3000, insurance=1200, repairs=800, depreciation=7000)]),
         {"stops": [], "/scheduleELine24": 3000, "/scheduleELine26": 3000, "/schedule1Line5": 3000, "/form1040Line11a": 83000}),
        ("Schedule E: rental loss under the $25,000 allowance is allowed in full", "Agent says rental losses are never deductible against wages.",
         "Line 21 -12,000; MAGI 100,000: line 7 50,000, line 8 25,000, line 9 12,000. All allowed: line 22 -12,000; AGI 88,000.",
         base(y, w2s=[w2(100000)], rentals=[rental(rents=18000, mortgageInterest=12000, taxes=4000, depreciation=10000, repairs=4000)]),
         {"stops": [], "/form8582Line6": 100000, "/form8582Line9": 12000, "/scheduleELine26": -12000, "/form1040Line11a": 88000}),
        ("Schedule E: the allowance phases out above $100,000 of MAGI", "Agent deducts the whole loss at 130,000 of income.",
         "MAGI 130,000: line 7 20,000, line 8 10,000, line 9 10,000; 2,000 unallowed carries to next year. AGI 120,000.",
         base(y, w2s=[w2(130000)], rentals=[rental(rents=18000, mortgageInterest=12000, taxes=4000, depreciation=10000, repairs=4000)]),
         {"stops": [], "/form8582Line9": 10000, "/scheduleELine26": -10000, "/scheduleECarryforward": 2000, "/form1040Line11a": 120000,
          "flags": ["/flagsRentalLossCarryforward"]}),
        ("Form 8582: the self-employment tax deduction does not lower MAGI", "Agent uses AGI, which the self-employment tax deduction has already lowered, so the allowance comes out too big.",
         "Wages 100,000 + Schedule C 30,000 = MAGI 130,000 (the SE tax deduction is left out of MAGI): line 7 20,000, line 8 10,000, line 9 10,000; 2,000 carries over.",
         base(y, w2s=[w2(100000)], businesses=[{"name": "Shop", "forProfit": True, "specialCases": False, "grossReceipts": 30000, "materiallyParticipated": True}],
              answers={"qbiOtherSources": False, "qbiHasCarryforward": False}, rentals=[rental(rents=18000, mortgageInterest=12000, taxes=4000, depreciation=10000, repairs=4000)]),
         {"stops": [], "/form8582Line6": 130000, "/form8582Line9": 10000, "/scheduleECarryforward": 2000}),
        ("Form 8582: the allowance is split between two rentals by their losses", "Agent applies the allowance to one property only.",
         "Losses 9,000 and 3,000; MAGI 140,000 gives line 9 5,000. Part VI: 5,000 x 9/12 = 3,750 and 1,250. Part VII: unallowed 5,250 and 1,750.",
         base(y, w2s=[w2(140000)], rentals=[rental(name="A", rents=10000, otherExpenses=19000), rental(name="B", rents=5000, otherExpenses=8000)]),
         {"stops": [], "/form8582Line9": 5000, "/scheduleELine25": -5000, "/scheduleECarryforward": 7000, "/scheduleELine26": -5000}),
        ("Form 8582: income this year frees last year's unallowed loss", "Agent forgets the prior-year loss carried on Form 8582.",
         "Line 21 +4,000 with a 6,000 prior-year loss: overall -2,000, within the allowance; line 22 -6,000; line 24 4,000, line 25 -6,000, line 26 -2,000.",
         base(y, w2s=[w2(100000)], rentals=[rental(rents=10000, otherExpenses=6000, priorUnallowedLoss=6000)]),
         {"stops": [], "/form8582Line1d": -2000, "/form8582Line9": 2000, "/scheduleELine24": 4000, "/scheduleELine25": -6000, "/scheduleELine26": -2000}),
        ("Schedule E: married filing separately and living together: no allowance", "Agent gives a separate filer the $25,000 allowance.",
         "Lived with the spouse during the year: Part II is skipped, line 9 = 0; the whole 12,000 loss carries forward.",
         base(y, filingStatus="mfs", w2s=[w2(60000)], answers={"mfsLivedWithSpouse": True},
              deductions={"canBeClaimedAsDependent": False, "hasOtherItemizedDeductions": False, "form1040Line13b": 0, "spouseItemizes": False},
              rentals=[rental(rents=18000, mortgageInterest=12000, taxes=4000, depreciation=10000, repairs=4000)]),
         {"stops": [], "/form8582Line9": 0, "/scheduleELine26": 0, "/scheduleECarryforward": 12000}),
        ("Schedule E: royalties are not passive", "Agent runs royalties through Form 8582.",
         "Royalties 2,000 less 300 expenses: line 21 1,700, straight to line 24 and 26.",
         base(y, w2s=[w2(50000)], rentals=[{"propertyType": "royalties", "royalties": 2000, "otherExpenses": 300}]),
         {"stops": [], "/scheduleELine23b": 2000, "/scheduleELine26": 1700, "/schedule1Line5": 1700}),
        ("Schedule E: a home rented under 15 days is left off", "Agent reports two weeks of rent from the filer's own home.",
         "Personal use 30 days and 10 rental days: used as a home and rented under 15 days, so no rent and no rental expenses.",
         base(y, w2s=[w2(50000)], rentals=[rental(fairRentalDays=10, personalUseDays=30, rents=5000, utilities=200)]),
         {"stops": [], "/scheduleELine26": 0, "flags": ["/flagsRentalExcluded"]}),
        ("Schedule E: a vacation home used as a home and rented 15+ days stops", "Agent deducts all expenses of a vacation home.",
         "Personal use 30 days is more than 14 days and 10% of 20 rental days; rented 20 days: Pub. 527's limit applies.",
         base(y, w2s=[w2(50000)], rentals=[rental(fairRentalDays=20, personalUseDays=30, rents=5000, utilities=200)]), {"stops": ["/stopsRentalUsedAsHome"]}),
        ("Form 8960: rental income is net investment income", "Agent leaves rent out of the 3.8% tax.",
         "AGI 210,000 is 10,000 over 200,000; net investment income is the 20,000 rental profit: 3.8% of 10,000 = 380.",
         base(y, w2s=[w2(190000)], rentals=[rental(rents=30000, otherExpenses=10000)]),
         {"stops": [], "/form8960Line4a": 20000, "/form8960Line16": 10000, "/schedule2Line6": 380}),
        ("Wash sale bought back in an IRA: the broker's 1099-B shows none", "Agent deducts the loss because box 1g is blank.",
         "Sold for 1,500 with basis 2,000 (loss 500); the same stock was bought in a Roth IRA 15 days later. washSaleFound 500: column (g) +500 code W, "
         "gain 0; nothing deducted on line 7a.",
         base(y, w2s=[w2(60000)], sales=[{"description": "10 sh ABC", "form": "1099b", "term": "short", "proceeds": 1500, "basis": 2000, "basisReportedToIrs": True,
                                          "washSale": 0, "washSaleFound": 500}], answers={"hasUnreportedWashSale": False, "anyEmployerStockSales": False}),
         {"stops": [], "sales[0].g_adjustment": 500, "sales[0].g_codes": "W", "sales[0].h_gain_or_loss": 0, "/form1040Line7a": 0}),
        ("Wash sale loss carried into the replacement shares' basis (basis reported to the IRS)", "Agent uses the broker's basis, which leaves out the 1,000 wash sale loss from the spouse's account.",
         "Broker basis 2,100 stays in column (e); washBasisAdded 1,000 goes in column (g) as -1,000 code B: proceeds 2,600 - 2,100 - 1,000 = -500.",
         base(y, w2s=[w2(60000)], sales=[{"description": "10 sh ABC", "form": "1099b", "term": "long", "proceeds": 2600, "basis": 2100, "basisReportedToIrs": True,
                                          "washBasisAdded": 1000}], answers={"hasUnreportedWashSale": False, "anyEmployerStockSales": False}),
         {"stops": [], "sales[0].e_basis": 2100, "sales[0].g_adjustment": -1000, "sales[0].g_codes": "B", "sales[0].h_gain_or_loss": -500, "/form1040Line7a": -500}),
        ("Wash sale loss carried into basis (basis not reported to the IRS)", "Agent puts the correction in column (g) for a box B/E sale.",
         "Basis not reported to the IRS: the corrected basis 2,100 + 1,000 = 3,100 goes in column (e), column (g) is 0, code B: gain -500.",
         base(y, w2s=[w2(60000)], sales=[{"description": "10 sh ABC", "form": "1099b", "term": "long", "proceeds": 2600, "basis": 2100, "basisReportedToIrs": False,
                                          "washBasisAdded": 1000}], answers={"hasUnreportedWashSale": False, "anyEmployerStockSales": False}),
         {"stops": [], "sales[0].e_basis": 3100, "sales[0].g_adjustment": 0, "sales[0].g_codes": "B", "sales[0].h_gain_or_loss": -500, "sales[0].route": "Form 8949 box E"}),
    ]
    return out


for y, f in ((2026, "scenarios.json"), (2025, "scenarios_2025.json")):
    p = T / f
    d = [c for c in json.loads(p.read_text()) if not c["name"].startswith("Layers 17-19: ") and c["name"] not in OLD]
    for name, mistake, work, inp, exp in cases(y):
        d.append({"name": "Layers 17-19: " + name, "mistake": mistake, "work": work, "input": inp, "expect": exp})
    p.write_text(json.dumps(d, indent=1) + "\n")
    print(f"{f}: {len(cases(y))} layer 17-19 cases")
