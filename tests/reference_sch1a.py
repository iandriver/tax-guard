#!/usr/bin/env python3
"""
Independent re-implementation of Schedule 1-A (check 4), written from the 2026 draft form's line
text (2025 uses the same amounts; only where tips and overtime come from differs): tips and overtime lose $100 per full $1,000 of MAGI over $150,000 ($300,000 joint), car loan
interest loses $200 per $1,000 or part of $1,000 over $100,000 ($200,000 joint), seniors lose 6% of
MAGI over $75,000 ($150,000 joint). Married filing separately gets no tips, overtime or senior
deduction. Exact decimal arithmetic; whole steps by integer division. Reads JSON lines; writes lines.
"""
import json, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import ref_years as Y
from decimal import Decimal as Dm, ROUND_HALF_UP
D = lambda x: Dm(str(x))
r0 = lambda x: int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
num = lambda x: int(x) if x == int(x) else float(x)
def full_thousands(x):   # "decrease to the next lower whole number"
    return (x // 1000) if x > 0 else Dm(0)
def any_thousands(x):    # "increase to the next higher whole number"
    if x <= 0: return Dm(0)
    q = x // 1000
    return q + 1 if q * 1000 < x else q
for line in sys.stdin:
    h = json.loads(line)
    fs, magi = h["filingStatus"], D(h["agi"])
    joint, sep = fs == "mfj", fs == "mfs"
    ok = (not sep) and h["validSsn"]
    if Y.TIPS_FROM == "box12":   # 2026: W-2 box 12 codes TP (tips) and TT (overtime)
        tp = sum(D(c["amount"]) for w in h["w2s"] for c in w.get("box12", []) if c["code"] == "TP")
        tt = sum(D(c["amount"]) for w in h["w2s"] for c in w.get("box12", []) if c["code"] == "TT")
    else:                        # 2025: tips from box 7 unless the filer's records say otherwise; overtime from records
        tp = sum(D(w.get("qualifiedTips", w.get("box7", 0))) for w in h["w2s"])
        tt = sum(D(w.get("qualifiedOvertime", 0)) for w in h["w2s"])
    cut = full_thousands(magi - (300000 if joint else 150000)) * 100
    tips = max(min(tp, D(25000)) - cut, Dm(0)) if ok else Dm(0)
    ot = max(min(tt, D(25000 if joint else 12500)) - cut, Dm(0)) if ok else Dm(0)
    car_total = sum(max(D(v["interest"]) - D(v.get("deductedElsewhere", 0)), Dm(0))
                    for v in h["vehicleLoans"] if v["newVehicle"] and v["assembledInUs"] and v["loanQualifies"])
    car = max(min(car_total, D(10000)) - any_thousands(magi - (200000 if joint else 100000)) * 200, Dm(0))
    l40 = (max(magi - (150000 if joint else 75000), Dm(0)) * D("0.06")).quantize(Dm("0.01"), rounding=ROUND_HALF_UP)   # line 40 kept to the cent
    per = max(D(6000) - l40, Dm(0))
    seniors = (per if ok and h["you65"] else Dm(0)) + (per if ok and joint and h["spouse65"] else Dm(0))
    print(json.dumps({"id": h["id"], "l15": num(tips), "l27": num(ot), "l36": num(car), "l43": num(seniors),
                      "l13a": r0(tips + ot + car + seniors)}))
