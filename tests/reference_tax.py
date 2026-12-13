#!/usr/bin/env python3
"""
Independent re-implementation for check 4 (random cross-engine tests).
Ordinary tax: Tax Table midpoints below $100,000 (verified against the printed table),
Tax Computation Worksheet encoding ("rate x income - subtraction", source B) at $100,000 and up.
The graph uses the Rev. Proc. encoding ("base + rate x excess", source A), so the two
share no bracket arithmetic. QDCGT: lines 1-25 typed from the worksheet text.
Reads cases (JSON lines) on stdin, writes expected tax per case.
"""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).parent))
from ref_years import YEAR
P = yaml.safe_load((Path(__file__).resolve().parent.parent / f"params/ty{YEAR}.yaml").read_text())
table = {tuple(r[:2]): r[2:] for r in json.loads((Path(__file__).parent / f"tax_table_{YEAR}.json").read_text())}
COL = {"single": 0, "mfj": 1, "mfs": 2, "hoh": 3, "qss": 1}
KEY = {"qss": "mfj"}

def r0(x): return int(Dm(str(x)).quantize(Dm("1"), rounding=ROUND_HALF_UP))

def ordinary(x, st):
    if x < 100000:
        for (a, b), v in table.items():
            if a <= x < b: return v[COL[st]]
        return 0
    rows = [r for r in P["brackets"][KEY.get(st, st)] if "subtraction" in r]
    for i, r in enumerate(rows):
        top = rows[i + 1]["floor"] if i + 1 < len(rows) else float("inf")
        if x <= top or i == len(rows) - 1:
            if x <= top and (x > r["floor"] or i == 0):
                return r0(Dm(str(r["rate"])) * Dm(str(x)) - Dm(str(r["subtraction"])))
    raise ValueError(x)

def qdcgt(ti, qd, cgd, st):
    k = KEY.get(st, st)
    l1, l2, l3 = ti, qd, cgd
    l4 = l2 + l3; l5 = max(0, l1 - l4)
    l6 = P["capital_gains"]["zero_rate_max"][k]; l7 = min(l1, l6); l8 = min(l5, l7); l9 = l7 - l8
    l10 = min(l1, l4); l12 = l10 - l9; l13 = P["capital_gains"]["fifteen_rate_max"][k]
    l14 = min(l1, l13); l15 = l5 + l9; l16 = max(0, l14 - l15); l17 = min(l12, l16)
    l18 = Dm(str(l17)) * Dm("0.15"); l19 = l9 + l17; l20 = l10 - l19; l21 = Dm(str(l20)) * Dm("0.20")
    l22 = ordinary(l5, st); l23 = l18 + l21 + l22; l24 = ordinary(l1, st)
    return r0(min(l23, l24))

if __name__ == "__main__":
  for line in sys.stdin:
    c = json.loads(line)
    t = qdcgt(c["ti"], c["qd"], c["cgd"], c["st"]) if (c["qd"] or c["cgd"]) else ordinary(c["ti"], c["st"])
    print(json.dumps({"id": c["id"], "tax": t}))
