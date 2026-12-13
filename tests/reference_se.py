#!/usr/bin/env python3
"""
Independent re-implementation for the self-employment layer (check 4). Written from the Schedule C,
Schedule SE and Form 8959 Part IV line text, not from the graph. Products are kept to the cent
(half-even), then whole-dollar lines are rounded half-up, the same convention as the other references.
Schedule C: line 9 = actual car costs + Jan-Jun miles x $0.725 + Jul-Dec miles x $0.76 + parking/tolls;
line 24b = half of meals; line 30 = smaller of line 29 (not below 0) or $5 x up to 300 sq ft.
Schedule SE per person: line 4a = 92.35% of a positive line 3; under $400 nothing; line 9 = $184,500 less
W-2 boxes 3 + 7; line 10 = 12.4% x smaller of 6 and 9; line 11 = 2.9% x 6; line 12 whole dollars;
line 13 = half of 12. Form 8959 Part IV: line 13 = both spouses' line 6; line 16 = threshold less all
Medicare wages; line 18 = 0.9% x (13 - 16). Reads households (JSON lines) on stdin.
"""
import json, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import ref_years as Y
from decimal import Decimal as Dm, ROUND_HALF_UP, ROUND_HALF_EVEN
D = lambda x: Dm(str(x))
c = lambda x: x.quantize(Dm("0.01"), rounding=ROUND_HALF_EVEN)
r0 = lambda x: int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
EXP = ["advertising", "commissions", "contractLabor", "depletion", "depreciation", "employeeBenefits", "insurance", "mortgageInterest",
       "vehicleLoanInterest", "otherInterest", "legal", "office", "pensionPlans", "rentVehicles", "rentOther", "repairs", "supplies",
       "taxesLicenses", "travel", "utilities", "wages", "energyEfficientBuildings", "otherExpenses"]
THRESH = {"mfj": 250000, "mfs": 125000}
for line in sys.stdin:
    h = json.loads(line)
    g = lambda d, k: D(d.get(k, 0))
    out = {"id": h["id"], "l31": []}
    prof = {False: Dm(0), True: Dm(0)}
    for b in h.get("businesses", []):
        l7 = g(b, "grossReceipts") - g(b, "returns") - g(b, "costOfGoodsSold") + g(b, "otherIncome")
        l9 = g(b, "carActual") + c(g(b, "milesJanJun") * D(Y.MILES[0])) + c(g(b, "milesJulDec") * D(Y.MILES[1])) + g(b, "parkingTolls")
        l28 = sum((g(b, k) for k in EXP), Dm(0)) + l9 + c(g(b, "mealsPaid") * D("0.5"))
        l29 = l7 - l28
        l30 = min(max(l29, Dm(0)), c(min(g(b, "homeOfficeSqFt"), Dm(300)) * 5))
        l31 = l29 - l30
        out["l31"].append(float(l31)); prof[bool(b.get("isSpouse", False))] += l31
    se6 = {}
    for sp in (False, True):
        l3 = prof[sp]
        l4a = c(l3 * D("0.9235")) if l3 > 0 else l3
        l6 = l4a if l4a >= 400 else Dm(0)
        l8a = sum((g(w, "box3") + g(w, "box7") for w in h.get("w2s", []) if bool(w.get("isSpouse", False)) == sp), Dm(0))
        l9 = max(Dm(Y.SE_BASE) - l8a, Dm(0))
        l12 = r0(c(min(l6, l9) * D("0.124")) + c(l6 * D("0.029")))
        se6[sp] = l6
        who = "Spouse" if sp else "You"
        out[f"se12{who}"] = l12; out[f"se13{who}"] = r0(D(l12) * D("0.5"))
    thr = Dm(THRESH.get(h["filingStatus"], 200000))
    l16 = max(thr - sum((g(w, "box5") for w in h.get("w2s", [])), Dm(0)), Dm(0))
    out["s2_11"] = r0(c(max(se6[False] + se6[True] - l16, Dm(0)) * D("0.009")))
    if Y.YEAR == 2025:   # 2025 Schedule 2 line 11 holds all Additional Medicare Tax: wages (8959 line 7) too
        mw = sum((g(w, "box5") for w in h.get("w2s", [])), Dm(0))
        out["s2_11"] = r0(c(max(mw - thr, Dm(0)) * D("0.009"))) + r0(c(max(se6[False] + se6[True] - l16, Dm(0)) * D("0.009")))
    out["s2_4"] = out["se12You"] + out["se12Spouse"]
    out["s1_3"] = r0(sum(prof.values()))
    out["s1_15"] = out["se13You"] + out["se13Spouse"]
    wages = r0(sum((g(w, "box1") for w in h.get("w2s", [])), Dm(0)))
    out["l9"] = wages + out["s1_3"]; out["l10"] = out["s1_15"]; out["agi"] = out["l9"] - out["l10"]
    out["l25b"] = r0(sum((g(n, "box4") for n in h.get("nec", [])), Dm(0)))
    print(json.dumps(out))
