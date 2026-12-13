#!/usr/bin/env python3
"""
Independent reference for layer 15 (check 4): Form 8863 (2025 and 2026), its Credit Limit Worksheet, and the
Student Loan Interest Deduction Worksheet (Schedule 1 line 21), typed from the form and instruction text, not
from the graph or params/. Adapted from the draft reference (drafts/education/reference_education.py) to round
the way the graph does: the line 6/17 and worksheet line 7 decimals to 3 places, Form 8863 lines 7, 8 and 18 and
Schedule 1 line 21 to whole dollars (the forms allow either cents or whole dollars).

Reads JSON lines on stdin, one per household:
  id, year, filingStatus, filerIdOk, under24NoRefund, tax (Form 1040 line 18), otherCredits (Schedule 3 lines 1 + 2),
  line9 (Form 1040 line 9), adjustments (Schedule 1 lines 13, 15, 18), loan {interestPaid, paidFrom529Earnings, qualifies},
  students [{isDependent, idOk, received1098T, tuitionPaid, courseMaterials, taxFreeAssistance, refunds, paidWith529,
             aotcClaimed4Years, halfTimeDegree, firstFourYearsDone, felonyDrug}]
Writes per household: magi, line21, sli {1, 4, 6, 7, 8}, students [{27..31}], f8863 {1, 4, 6, 7, 8, 9, 10, 11, 12, 18, 19}.
"""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP, ROUND_HALF_EVEN

def D(x): return Dm(str(x or 0))
def cents(x): return x.quantize(Dm("0.01"), rounding=ROUND_HALF_EVEN)
def whole(x): return x.quantize(Dm("1"), rounding=ROUND_HALF_UP)
def out(x):
    x = cents(Dm(x)); return int(x) if x == x.to_integral() else float(x)

LIMIT = {"mfj": 180000, "other": 90000}       # Form 8863 lines 2 and 13
RANGE = {"mfj": 20000, "other": 10000}        # lines 5 and 16
SLI_START = {2026: {"mfj": 175000, "other": 85000}, 2025: {"mfj": 170000, "other": 85000}}
SLI_RANGE = {"mfj": 30000, "other": 15000}

def thousandths(excess, rng):
    """A decimal 'rounded to at least three places', at most 1.000, as thousandths."""
    if excess >= rng: return Dm(1000)
    return whole(cents(excess * 1000 / Dm(rng)))

def times(x, t): return cents(cents(x * t) / 1000)

def run(h):
    y, fs = int(h["year"]), h["filingStatus"]; g = "mfj" if fs == "mfj" else "other"
    r = {"id": h["id"]}
    # student loan interest worksheet (MAGI before line 21; MFS or a "no" to the qualified-loan question: nothing)
    loan = h.get("loan") or {}
    l1 = Dm(0)
    if fs != "mfs" and loan.get("qualifies") and D(loan.get("interestPaid")) > 0:
        l1 = min(max(D(loan.get("interestPaid")) - D(loan.get("paidFrom529Earnings")), Dm(0)), Dm(2500))
    l4 = D(h["line9"]) - D(h["adjustments"])
    l6 = max(l4 - SLI_START[y][g], Dm(0))
    t7 = thousandths(l6, SLI_RANGE[g]) if l6 > 0 else Dm(0)
    l8 = times(l1, t7)
    line21 = whole(l1 - l8) if l1 > 0 else Dm(0)
    r["sli"] = {"1": out(l1), "4": out(l4), "6": out(l6), "7": int(t7), "8": out(l8)}
    r["line21"] = out(line21)
    magi = l4 - line21
    r["magi"] = out(magi)
    # who may claim (dependent filers stop before this test; MFS can't)
    may = fs != "mfs" and magi < LIMIT[g]
    filer_ok = bool(h.get("filerIdOk", True))
    open_ = may and (filer_ok or y == 2025)
    sum30, sum31, studs = Dm(0), Dm(0), []
    for s in h.get("students", []):
        row = {}
        id_needed = True if y == 2025 else bool(s.get("isDependent"))
        counted = open_ and s.get("received1098T", True) and (s.get("idOk", True) or not id_needed)
        aotc = counted and not s.get("aotcClaimed4Years") and s.get("halfTimeDegree") and not s.get("firstFourYearsDone") and not s.get("felonyDrug") \
            and (filer_ok if y == 2025 else True)
        off = D(s.get("taxFreeAssistance")) + D(s.get("refunds")) + D(s.get("paidWith529"))
        if aotc:
            adj = max(D(s.get("tuitionPaid")) + D(s.get("courseMaterials")) - off, Dm(0))
            l27 = min(adj, Dm(4000)); l28 = max(l27 - 2000, Dm(0)); l29 = cents(l28 * Dm("0.25"))
            l30 = l27 if l28 == 0 else l29 + 2000
            row = {"27": out(l27), "28": out(l28), "29": out(l29), "30": out(l30), "31": 0}; sum30 += l30
        else:
            l31 = max(D(s.get("tuitionPaid")) - off, Dm(0)) if counted else Dm(0)
            row = {"27": 0, "28": 0, "29": 0, "30": 0, "31": out(l31)}; sum31 += l31
        studs.append(row)
    r["students"] = studs
    f = {"1": out(sum30), "10": out(sum31)}
    line4 = Dm(LIMIT[g]) - magi
    f["4"] = out(line4)
    T = thousandths(line4, RANGE[g]) if line4 > 0 else None
    f["6"] = None if T is None else int(T)
    l7 = Dm(0) if T is None else whole(times(sum30, T))
    l8 = Dm(0) if (h.get("under24NoRefund") and fs != "mfj") else whole(cents(l7 * Dm("0.40")))
    l9 = l7 - l8
    l11 = min(sum31, Dm(10000)); l12 = cents(l11 * Dm("0.20"))
    l18 = Dm(0) if T is None else whole(times(l12, T))
    lim = max(D(h["tax"]) - D(h["otherCredits"]), Dm(0))
    l19 = min(l18 + l9, lim)
    f.update({"7": out(l7), "8": out(l8), "9": out(l9), "11": out(l11), "12": out(l12), "18": out(l18), "19": out(l19)})
    r["f8863"] = f
    return r

if __name__ == "__main__":
    for line in sys.stdin:
        if line.strip(): print(json.dumps(run(json.loads(line))))
