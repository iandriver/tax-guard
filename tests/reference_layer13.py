#!/usr/bin/env python3
"""
Independent reference for layer 13, the QBI deduction on Form 8995 (check 4). Written from the Form 8995 line text
and its instructions (2026 and 2025 final), not from the graph. Thresholds typed by hand: 2026 Form 8995 header
($201,750 / $201,775 MFS / $403,500 MFJ), 2025 Form 8995 header ($197,300 / $394,600 MFJ); 2026 line 16 ($400 when
active QBI is at least $1,000). The Schedule SE deduction for each person comes in from the graph (Schedule SE is
cross-checked by tests/reference_se.py); everything else is worked here. 20% products are rounded half-up to whole
dollars, the project's convention. Reads households (JSON lines) on stdin, writes one result per line.

Who is asked what (mirrors the order on the form): Form 8995 is figured when line 11 is at or below the threshold and
the filer has no K-1, PTP, cooperative, aggregation or released-loss amounts (asked when there is a Schedule C or
other income); otherwise line 13b is the typed amount. Material participation (2026) is asked for a profitable
business only when the $400 minimum could change the deduction (line 15 under $400 and line 2 at least $1,000);
otherwise participation is assumed, which can't change line 17.
"""
import json, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import ref_years as Y
from decimal import Decimal as Dm, ROUND_HALF_UP
D = lambda x: Dm(str(x or 0))
r0 = lambda x: int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
THR = {2026: {"mfj": 403500, "mfs": 201775, "other": 201750}, 2025: {"mfj": 394600, "mfs": 197300, "other": 197300}}[Y.YEAR]

for line in sys.stdin:
    h = json.loads(line)
    fs = h["filingStatus"]; a = h.get("answers", {})
    thr = THR["mfj"] if fs == "mfj" else THR["mfs"] if fs == "mfs" else THR["other"]
    biz = [b for b in h.get("businesses", []) if b["profit"] != 0]
    se_total = sum(h["seDeduction"].values())
    divs = h.get("dividends", [])
    qd = sum(d.get("box1b", 0) for d in divs); cgd = sum(d.get("box2a", 0) for d in divs)
    other = a.get("hasOtherIncomeOrAdjustments", False)
    if other:
        agi = h["typedAgi"]
    else:
        agi = sum(w["box1"] for w in h.get("w2s", [])) + sum(d.get("box1a", 0) for d in divs) + cgd + sum(b["profit"] for b in biz) - se_total
    l11 = agi - Y.STD[fs]
    out = {"id": h["id"], "stops": [], "flags": []}
    base = l11 <= thr
    reit_any = sum(d.get("box5", 0) for d in divs) > 0
    asked_other = base and (other or bool(biz))
    other_sources = a.get("qbiOtherSources", False) if asked_other else False
    computed = base and not other_sources
    out["computed"] = computed
    if not computed:
        out["line13b"] = h["typedQbi"] if (biz or reit_any or other) else 0   # wages and interest alone are never QBI
        if biz or reit_any or other_sources:
            out["flags"].append("/flagsQbiTyped")
        print(json.dumps(out)); continue
    has_cf = a.get("qbiHasCarryforward", False) if (biz or reit_any) else False
    cf = a.get("qbiLossCarryforward", 0) if has_cf else 0
    cf_reit = a.get("qbiReitLossCarryforward", 0) if has_cf else 0
    adj = sum(b.get("qbiOtherAdjustments", 0) for b in biz if other and b["profit"] > 0)
    L = {}
    L[2] = sum(b["profit"] for b in biz) - se_total - adj
    L[3] = -cf
    L[4] = max(L[2] + L[3], 0)
    L[5] = r0(D(L[4]) * D("0.2"))
    L[6] = sum(d.get("box5", 0) for d in divs if d.get("box5HeldOver45Days"))
    L[7] = -cf_reit
    L[8] = max(L[6] + L[7], 0)
    L[9] = r0(D(L[8]) * D("0.2"))
    L[10] = L[5] + L[9]
    L[11] = l11
    L[12] = qd + cgd                       # no Schedule D here: net capital gain is line 7a
    L[13] = max(L[11] - L[12], 0)
    L[14] = r0(D(L[13]) * D("0.2"))
    L[15] = min(L[10], L[14])
    if Y.YEAR == 2026:
        could = L[15] < 400 and L[2] >= 1000
        def part(b):
            if b["profit"] < 0 or (could and b["profit"] > 0):
                return b.get("materiallyParticipated", True)
            return True
        passive = [b for b in biz if not part(b)]; active = [b for b in biz if part(b)]
        if could and passive and active:
            out["stops"].append("/stopsQbiMinimumMixed")
        act = L[2] + L[3] if not passive else 0   # line 16 instructions: the prior-year loss carryforward counts
        if could and not passive and act < 1000:
            out["flags"].append("/flagsQbiMinimumCarryforward")
        L[16] = 400 if act >= 1000 else 0
        L[17] = max(L[15], L[16])
        ded = L[17]
    else:
        ded = L[15]
    L[18] = min(L[2] + L[3], 0)
    L[19] = min(L[6] + L[7], 0)
    if L[18] < 0 or L[19] < 0:
        out["flags"].append("/flagsQbiCarryforward")
    out["lines"] = {str(k): v for k, v in L.items()}
    out["line13b"] = ded
    print(json.dumps(out))
