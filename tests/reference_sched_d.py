#!/usr/bin/env python3
"""
Independent re-implementation of Form 8949 / Schedule D for the random sales cross-check.
Written from the 2026 draft Schedule D, its instructions (Capital Loss Carryover Worksheet)
and the Form 8949 instructions, not from tools/build_graph.py. Ordinary tax and the QDCGT
worksheet come from reference_tax.py. Reads cases (JSON lines), writes results.
"""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from reference_tax import ordinary, qdcgt, P

def r0(x): return int(Dm(str(x)).quantize(Dm("1"), rounding=ROUND_HALF_UP))

def sale(s):
    rep = s.get("basis")
    emp = s.get("isEmployerStock", False)
    if rep is not None: e = Dm(str(rep))
    elif emp: e = Dm(str(s["correctBasis"]))
    else: e = Dm(str(s["ownBasis"]))
    code_b = (Dm(str(rep)) - Dm(str(s["correctBasis"]))) if (emp and rep is not None) else Dm(0)
    g = Dm(str(s.get("washSale", 0))) + code_b
    h = Dm(str(s["proceeds"])) - e + g
    on_form = s["form"] in ("1099b", "1099da")
    digital = s["form"] in ("1099da", "noneDigital")
    short = s["term"] == "short"
    if on_form and s.get("basisReportedToIrs") and rep is not None and g == 0:
        return ("1a" if short else "8a"), h
    group = 0 if (on_form and s.get("basisReportedToIrs")) else 1 if on_form else 2
    line = (["1b", "2", "3"] if short else ["8b", "9", "10"])[group]
    return line, h   # digital boxes G-L land on the same lines as A-F

def carryover(a):
    if not a.get("hasCapitalLossCarryover"): return 0, 0
    l1 = a["prior2025Line15"]; l2 = -a["prior2025SchedDLine21"]; l3 = max(l1 + l2, 0); l4 = min(l2, l3)
    p7, p15 = a["prior2025SchedDLine7"], a["prior2025SchedDLine15"]
    st = lt = 0
    l5 = -p7 if p7 < 0 else 0
    if p7 < 0:
        l6 = max(p15, 0); l7 = l4 + l6; st = max(l5 - l7, 0)
    if p15 < 0:
        l9 = -p15; l10 = max(p7, 0); l11 = max(l4 - l5, 0); l12 = l10 + l11; lt = max(l9 - l12, 0)
    return st, lt

for line in sys.stdin:
    c = json.loads(line)
    tot = {k: Dm(0) for k in ["1a", "1b", "2", "3", "8a", "8b", "9", "10"]}
    for s in c["sales"]:
        ln, h = sale(s); tot[ln] += h
    st, lt = carryover(c["answers"])
    cgd = r0(sum(Dm(str(d["box2a"])) for d in c.get("dividends", [])))
    g6781 = Dm(str(c.get("form6781", {}).get("netGain", 0)))           # Form 6781 line 7
    l4 = r0((g6781 * Dm("0.40")).quantize(Dm("0.01"), rounding=ROUND_HALF_UP))    # line 8: 40% short-term
    l11 = r0((g6781 * Dm("0.60")).quantize(Dm("0.01"), rounding=ROUND_HALF_UP))   # line 9: 60% long-term
    l7 = sum(r0(tot[k]) for k in ["1a", "1b", "2", "3"]) + l4 - r0(st)
    l15 = sum(r0(tot[k]) for k in ["8a", "8b", "9", "10"]) + l11 + cgd - r0(lt)
    l16 = l7 + l15
    limit = 1500 if c["filingStatus"] == "mfs" else 3000
    l21 = -min(-l16, limit) if l16 < 0 else 0
    f7a = l16 if l16 > 0 else l21
    qd = sum(d["box1b"] for d in c.get("dividends", []))
    both = l15 > 0 and l16 > 0
    q3 = min(l15, l16) if both else 0
    ti = c["answers"]["taxableIncome"]
    tax = qdcgt(ti, qd, q3, c["filingStatus"]) if (both or qd > 0) else ordinary(ti, c["filingStatus"])
    print(json.dumps({"id": c["id"], "l7": l7, "l15": l15, "l21": l21, "f7a": f7a, "q3": q3, "tax": tax}))
