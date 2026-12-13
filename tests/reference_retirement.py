#!/usr/bin/env python3
"""
Independent re-implementation for the 1099-R layer (check 4). Follows the line 4 and 5
instructions directly: traditional IRA payouts are fully taxable (box 1) less rollovers and QCDs;
pensions use box 2a less rollovers; code G uses box 2a; code Q is not taxable; box 1 goes on line
4a/5a only when part is not taxable; code 1 without an exception owes 10% of the taxable part.
Reads households (JSON lines) on stdin; writes expected lines.
"""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP
sys.path.insert(0, __import__("os").path.dirname(__file__))
from reference_tax import ordinary
import ref_years as Y
D = lambda x: Dm(str(x))
r0 = lambda x: int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
STD = Y.STD
for line in sys.stdin:
    h = json.loads(line)
    l4a = l4b = l5a = l5b = early = wh = Dm(0)
    for r in h["retirement"]:
        codes = r["codes"]
        ira = r.get("ira", False) or any(c in codes for c in "JQT")
        if "Q" in codes:
            taxable = Dm(0)
        elif r.get("ira") and not any(c in codes for c in "JQT"):
            taxable = max(Dm(0), D(r["box1"]) - D(r.get("rolledOver", 0)) - D(r.get("qcd", 0)))
        else:
            taxable = max(Dm(0), D(r.get("box2a", 0)) - D(r.get("rolledOver", 0)))
        gross = D(r["box1"]) if taxable < D(r["box1"]) else Dm(0)
        if ira: l4a += gross; l4b += taxable
        else: l5a += gross; l5b += taxable
        if "1" in codes: early += taxable
        wh += D(r.get("box4", 0))
    agi = r0(l4b) + r0(l5b)
    ti = max(0, agi - STD[h["filingStatus"]])
    print(json.dumps({"id": h["id"], "l4a": r0(l4a), "l4b": r0(l4b), "l5a": r0(l5a), "l5b": r0(l5b), "s2_5": r0(early * Dm("0.10")),
                      "l25b": r0(wh), "agi": agi, "l16": ordinary(ti, h["filingStatus"])}))
