#!/usr/bin/env python3
"""
Independent reference for layer 16 (penalty and estimates): Form 2210 Part I, Part III Section A lines 10-18 and the
penalty worksheet (Worksheet for Form 2210, Part III, Section B), plus Form 1040-ES worksheet lines 12a-14b and the
quarterly amounts. Typed from the form and instruction text (2025 Form 2210 and instructions, 2026 draft Form 2210,
2026 Form 1040-ES, Pub. 505, the Revenue Rulings for the rates; the January 31 date moved to the next business day, as the
2026 Form 1040-ES prints it: February 1, 2027), not from params/ or mcp/.

Section A is done literally, column by column (lines 10-18). The worksheet starts from each column's line 17 and
applies later payments in date order to the earliest unpaid column (line 1b note). One reading choice, the same one
mcp/estimated_tax.mjs makes: withholding, counted as one-fourth on each due date, is listed on line 1b like any other
payment when it pays an earlier column (the instructions say not to list withholding on line 1b; read literally that
would leave a column's withholding unused once Section A line 14 spends it on an earlier column; IRC 6654(b)(3) credits
payments to the earliest unpaid installment).

Reads JSON lines on stdin: id, year, line22, otherTaxes, refundable, withholding, filingStatus, prior {tax, agi} or null,
payments [{date, amount}], overpaymentApplied, filingDate, paidWithReturn (or null), es {expectedTax, expectedWithholding,
overpaymentApplied} (optional), agi.
Writes: part1 {4,5,6,7,8,9}, owes, line17 [a,b,c,d], penalty (cents), es {12b,12c,14a,quarter} or null.
"""
import json, sys
from datetime import date, timedelta
from decimal import Decimal as Dm, ROUND_HALF_UP

def D(x): return Dm(str(x or 0))
def cents(x): return x.quantize(Dm("0.01"), rounding=ROUND_HALF_UP)
def out(x):
    x = cents(Dm(x)); return int(x) if x == x.to_integral() else float(x)
def d(s): return date.fromisoformat(s)

YEARS = {
    # Form 2210 Part III column headings; worksheet rate periods (start date on line 2/5/8/11, end date, rate)
    2026: dict(due=["2026-04-15", "2026-06-15", "2026-09-15", "2027-01-15"], end="2027-04-15", jan31="2027-02-01",
               periods=[("2026-04-15", "2026-06-30", "0.06"), ("2026-06-30", "2026-09-30", "0.07"),
                        ("2026-09-30", "2026-12-31", "0.07"), ("2026-12-31", "2027-04-15", "0.08")]),
    2025: dict(due=["2025-04-15", "2025-06-15", "2025-09-15", "2026-01-15"], end="2026-04-15", jan31="2026-02-02",
               periods=[("2025-04-15", "2025-06-30", "0.07"), ("2025-06-30", "2025-09-30", "0.07"),
                        ("2025-09-30", "2025-12-31", "0.07"), ("2025-12-31", "2026-04-15", "0.07")]),
}

def weekend_ok(paid, due):
    """Pub. 505: a due date on a Saturday or Sunday moves to the next business day."""
    nxt = d(due)
    while nxt.weekday() >= 5: nxt += timedelta(days=1)
    return d(paid) <= nxt

def one(c):
    Y = YEARS[c["year"]]
    line1, line2, line3 = D(c["line22"]), D(c["otherTaxes"]), D(c["refundable"])
    line4 = line1 + line2 - line3
    line5 = cents(line4 * Dm("0.90"))
    line6 = D(c["withholding"])
    line7 = line4 - line6
    r = {"id": c["id"], "part1": {"4": out(line4), "5": out(line5), "6": out(line6), "7": out(line7), "8": None, "9": None},
         "owes": False, "line17": None, "penalty": 0}
    if line4 < 1000 or line7 < 1000: return r
    prior = c.get("prior")
    if prior is None: line9 = line5
    else:
        if D(prior["tax"]) <= 0: return r
        limit = 75000 if c["filingStatus"] == "mfs" else 150000
        line8 = cents(D(prior["tax"]) * (Dm("1.10") if D(prior["agi"]) > limit else 1))
        r["part1"]["8"] = out(line8)
        line9 = min(line5, line8)
    r["part1"]["9"] = out(line9)
    if line6 >= line9: return r
    due = Y["due"]
    # Table 1: payments with dates. Withholding one-fourth on each due date; last year's overpayment April 15.
    pays = [(due[k], cents(line6 / 4)) for k in range(4)]
    if D(c.get("overpaymentApplied")) > 0: pays.append((due[0], D(c["overpaymentApplied"])))
    for p in c["payments"]:
        k = next((k for k in range(4) if p["date"] <= due[k] or weekend_ok(p["date"], due[k])), None)
        pays.append((due[k] if k is not None and p["date"] > due[k] else p["date"], D(p["amount"])))
    filing = c.get("filingDate") or Y["end"]
    paid = sum(a for _, a in pays)
    ret = D(c["paidWithReturn"]) if c.get("paidWithReturn") is not None else max(line4 - paid, Dm(0))
    if ret > 0:
        pays.append((due[3] if filing <= Y["jan31"] else min(filing, Y["end"]), ret))
    # Section A
    inst = cents(line9 * Dm("0.25"))
    l17, l16p, l17p, l18p = [], Dm(0), Dm(0), Dm(0)
    for k in range(4):
        line10 = inst
        line11 = sum(a for dt, a in pays if dt <= due[k] and (k == 0 or dt > due[k - 1]))
        line12 = l18p if k else Dm(0)
        line13 = line11 + line12
        line14 = l16p + l17p if k else Dm(0)
        line15 = max(line13 - line14, Dm(0)) if k else line11
        line16 = (line14 - line13) if (k and line15 == 0) else Dm(0)
        line17 = line10 - line15 if line10 >= line15 else Dm(0)
        line18 = line15 - line10 if line15 > line10 else Dm(0)
        l17.append(line17); l16p, l17p, l18p = line16, line17, line18
    r["line17"] = [out(x) for x in l17]
    # Penalty worksheet: line 1a per column, line 1b payments made after the column date, earliest column first
    bal = list(l17)
    applied = [[] for _ in range(4)]   # (date paid, amount) per column
    for dt, a in sorted(pays):
        for k in range(4):
            if a <= 0: break
            if bal[k] <= 0 or dt <= due[k]: continue
            take = min(a, bal[k]); applied[k].append((min(dt, Y["end"]), take)); bal[k] -= take; a -= take
    for k in range(4):
        if bal[k] > 0: applied[k].append((Y["end"], bal[k]))
    total = Dm(0)
    for k in range(4):
        for paid_on, amount in applied[k]:
            for start, stop, rate in Y["periods"]:
                begin = max(d(start), d(due[k]))
                n = (min(d(paid_on), d(stop)) - begin).days
                if n <= 0: continue
                total += cents(amount * n / Dm(365) * Dm(rate))
    r["penalty"] = out(total)
    r["owes"] = total > 0
    return r

def es(c, r):
    """Form 1040-ES worksheet, next year: 12b from this year's tax (2210 line 4) and AGI."""
    e = c.get("es")
    if e is None: return None
    tax = max(D(r["part1"]["4"]), Dm(0))
    limit = 75000 if c["filingStatus"] == "mfs" else 150000
    l12b = cents(tax * (Dm("1.10") if D(c["agi"]) > limit else 1))
    if e.get("expectedTax") is not None:
        l11c = max(D(e["expectedTax"]), Dm(0)); l12a = cents(l11c * Dm("0.90")); l12c = min(l12a, l12b)
    else: l11c = None; l12c = l12b
    l13 = D(e["expectedWithholding"]) if e.get("expectedWithholding") is not None else D(c["withholding"])
    l14a = l12c - l13
    l14b = (l11c - l13) if l11c is not None else None
    required = l14a > 0 and (l14b is None or l14b >= 1000)
    return {"12b": out(l12b), "12c": out(l12c), "14a": out(l14a), "required": required, "quarter": out(cents(l14a * Dm("0.25"))) if required else 0}

for line in sys.stdin:
    if not line.strip(): continue
    c = json.loads(line)
    r = one(c)
    r["es"] = es(c, r)
    print(json.dumps(r))
