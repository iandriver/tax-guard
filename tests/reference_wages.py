#!/usr/bin/env python3
"""
Independent re-implementation for the W-2 layer (check 4, random cross-engine tests).
Amounts are typed here from the form text (Form 8959 lines 5 and 21, 1040 instructions for
Schedule 3 line 11, standard deduction chart), not read from params/ty2026.yaml.
Reads households (JSON lines) on stdin; writes the expected lines per household.
"""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP
sys.path.insert(0, __import__("os").path.dirname(__file__))
from reference_tax import ordinary
import ref_years as Y

D = lambda x: Dm(str(x))
def r0(x): return int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
def c2(x): return D(x).quantize(Dm("0.01"), rounding=ROUND_HALF_UP)
SS_MAX = D(Y.SS_MAX)                        # "amount withheld in excess of $11,439.00" (2025: $10,918.20)
AMT_THRESHOLD = {"mfj": 250000, "mfs": 125000}   # Form 8959 line 5; others $200,000
STD = Y.STD

for line in sys.stdin:
    h = json.loads(line)
    st, w2s = h["filingStatus"], h["w2s"]
    box = lambda w, b: D(w.get(b, 0))
    l1a = r0(sum(box(w, "box1") for w in w2s))
    l25a = r0(sum(box(w, "box2") for w in w2s))
    excess = Dm(0)
    for spouse in (False, True):
        mine = [w for w in w2s if bool(w.get("isSpouse")) == spouse]
        # any one employer's withholding over the maximum can't be claimed
        excess += max(Dm(0), sum(min(box(w, "box4"), SS_MAX) for w in mine) - SS_MAX)
    s3_11 = r0(excess)
    medicare_wages = sum(box(w, "box5") for w in w2s)
    over = max(Dm(0), medicare_wages - AMT_THRESHOLD.get(st, 200000))
    f8959_7 = r0(c2(over * D("0.009")))
    f8959_24 = r0(max(Dm(0), sum(box(w, "box6") for w in w2s) - c2(medicare_wages * D("0.0145"))))
    interest = r0(sum(D(i["box1"]) for i in h.get("interest", [])))
    agi = l1a + interest
    ti = max(0, agi - STD[st] - h["lines13"])
    print(json.dumps({"id": h["id"], "l1a": l1a, "l25a": l25a, "s3_11": s3_11, "s2_17b": f8959_7, "l25c": f8959_24,
                      "agi": agi, "l15": ti, "l16": ordinary(ti, st)}))
