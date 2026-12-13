#!/usr/bin/env python3
"""
Independent re-implementation of the 2026 standard deduction, Schedule A and line 12f, typed
from the draft Schedule A instructions' worksheets (SALT, mortgage insurance, charitable
limitation, itemized deduction) and the Form 1040 instructions. Not derived from build_graph.py.
Reads cases (JSON lines), writes results.
"""
import json, sys, math, os
sys.path.insert(0, os.path.dirname(__file__))
import ref_years as Y
from decimal import Decimal as Dm, ROUND_HALF_UP
def r0(x): return int(Dm(str(x)).quantize(Dm("1"), rounding=ROUND_HALF_UP))
def c2(x): return Dm(str(x)).quantize(Dm("0.01"), rounding=ROUND_HALF_UP)   # worksheet products are written in dollars and cents
D = lambda x: Dm(str(x))
STD = Y.STD
for line in sys.stdin:
    c = json.loads(line); st = c["filingStatus"]; d = c["deductions"]; ms = c.get("mortgages", [])
    mfs = st == "mfs"; agi = D(d["adjustedGrossIncome"]); g = lambda k: D(d.get(k, 0))
    std = 0 if (mfs and d.get("spouseItemizes")) else STD[st] + d.get("agedBlindBoxes", 0) * (Y.AGED_BLIND[0] if st in ("mfj", "qss", "mfs") else Y.AGED_BLIND[1])
    # line 4
    l4 = r0(max(g("medicalExpenses") - c2(agi * D("0.075")), 0))
    # SALT worksheet
    l5d = g("stateLocalIncomeOrSalesTax") + g("realEstateTax") + g("personalPropertyTax")
    if l5d <= (5000 if mfs else 10000):
        l5e = r0(l5d)
    else:
        w1 = D(Y.SALT_CAP); w5 = D(Y.SALT_START // 2 if mfs else Y.SALT_START)
        w8 = w1 - c2((agi - w5) * D("0.30")) if agi > w5 else w1
        w9 = max(w8, D(10000))
        l5e = r0(min(w9 / 2 if mfs else w9, l5d))
    # mortgage
    l8a = r0(sum(D(m.get("box1", 0)) + D(m.get("box6", 0)) for m in ms))
    mip = sum(D(m.get("box5", 0)) for m in ms)
    start, step, span = (50000, 500, 5000) if mfs else (100000, 1000, 10000)
    if not Y.MIP: l8d = 0                  # 2025: line 8d reserved, premiums not deductible
    elif agi <= start: l8d = r0(mip)
    else:
        w4 = math.ceil((agi - start) / step) * step
        w5 = min(D(w4) / span, D(1))
        l8d = r0(mip - c2(mip * w5))
    l10 = l8a + r0(g("mortgageInterestNotOn1098")) + r0(g("pointsNotOn1098")) + l8d
    # charity
    floor = c2(agi * D(Y.CHARITY_FLOOR)) if Y.CHARITY_FLOOR else 0   # 2025: no floor
    l15 = r0(max(g("cashGifts") + g("noncashGifts") - floor, 0))
    # itemized deduction worksheet
    gw, gl = (D(c.get("gambling", {}).get(k, 0)) for k in ("winnings", "losses"))
    lgam = r0(min(c2(gl * D(Y.GAMBLING_LOSS_SHARE)), gw))      # gambling losses: lesser of share of losses or winnings
    i1 = l4 + l5e + l10 + l15 + lgam
    thr = {"mfj": 768700, "qss": 768700, "single": 640600, "hoh": 640600, "mfs": 384350}[st]
    i4 = agi - g("form1040Line13b")
    l18 = r0(i1 - c2(min(D(i1), i4 - thr) * D("0.054"))) if (Y.TRIM and i4 > thr) else i1
    cap = 2000 if st == "mfj" else 1000
    f12 = r0(min(g("cashGiftsEligibleForLine12f"), D(cap))) if Y.LINE12F else 0
    itemize = bool(mfs and d.get("spouseItemizes")) or l18 > std + f12
    print(json.dumps({"id": c["id"], "std": std, "l4": l4, "l5e": l5e, "l8d": l8d, "l15": l15, "lgam": lgam, "l18": l18,
                      "itemizes": itemize, "l12e": l18 if itemize else std, "l12f": 0 if itemize else f12}))
