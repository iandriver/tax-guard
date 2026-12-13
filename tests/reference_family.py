#!/usr/bin/env python3
"""
Independent re-implementation for the family credits layer (check 4). Written from Pub. 501's dependent tests,
Schedule 8812, Form 2441 and the EIC instructions, not from the graph or params/. The EIC amount is looked up in
the EIC Table as printed (tests/eic_table_<year>.json, read from the instructions PDF), not computed.
Households: W-2 wages only (no Schedule C), taxable interest, dependents. Form 1040 line 16 is taken from the
graph (the tax itself is checked by tests/tax_table.test.mjs). Reads JSON lines on stdin.
"""
import json, sys, os, math
sys.path.insert(0, os.path.dirname(__file__))
import ref_years as Y
from decimal import Decimal as Dm, ROUND_HALF_UP
D = lambda x: Dm(str(x))
r0 = lambda x: int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
T = json.load(open(os.path.join(os.path.dirname(__file__), f"eic_table_{Y.YEAR}.json")))

def eic_lookup(x, st, n):
    if x < 1: return 0
    col = (6 if st == "mfj" else 2) + n
    for r in T["rows"]:
        if r[0] <= x < r[1]:
            end = T["stars"].get(f"{r[0]},{col}")
            return 0 if end and x >= end else r[col]
    return 0

def care_rate(agi, st):
    R = Y.CARE_RATE; g = "mfj" if st == "mfj" else "other"
    rate = R["start"]
    if agi > 15000: rate = max(R["middle"] if R["mid_until"] else 20, R["start"] - math.ceil((agi - 15000) / 2000))
    if R["mid_until"] and agi > R["mid_until"][g]:
        rate = max(20, R["middle"] - math.ceil((agi - R["mid_until"][g]) / R["step2"][g]))
    return D(rate) / 100

QC_REL = {"child", "grandchild", "sibling", "niece_nephew"}
QR_REL = QC_REL | {"parent", "other_relative"}
for line in sys.stdin:
    h = json.loads(line)
    st = h["filingStatus"]; mfj = st == "mfj"
    a = h["answers"]
    deps = []
    for d in h.get("dependents", []):
        rel, age = d["relationship"], d["age"]
        younger = d.get("youngerThanYou", True) if rel in ("sibling", "niece_nephew") else True
        student = d.get("student", False) and 19 <= age < 24
        disabled = d.get("disabled", False)
        age_ok = (age < 19 and younger) or (student and younger) or disabled
        qc = rel in QC_REL and age_ok and d["livedWithYouOverHalfYear"] and not d.get("providedOverHalfOwnSupport", False) and not d["filesJointReturn"]
        qr = (not qc and not d.get("qualifyingChildOfAnother", False) and (rel in QR_REL or (rel == "household_member" and d.get("livedWithYouAllYear", False)))
              and D(d.get("grossIncome", 0)) < Y.QR_INCOME and d.get("youProvidedOverHalfSupport", False) and not d["filesJointReturn"])
        base = (qc or qr) and d.get("citizenOrResident", True) and not d["filesJointReturn"]
        ssn = d["taxId"] == "ssn"; tin = d["taxId"] != "none"
        ctc = base and qc and age < 17 and ssn
        odc = base and not ctc and tin
        eic_cand = rel in QC_REL and age_ok and d["livedWithYouOverHalfYear"] and not d["filesJointReturn"]
        eic = eic_cand and d.get("livedInUsOverHalfYear", False) and ssn
        care_qp = base and qc and age < 13 and tin
        care = D(d.get("careExpenses", 0))
        care_disabled = age >= 13 and disabled and care > 0
        deps.append(dict(ctc=ctc, odc=odc, eic=eic, eic_cand=eic_cand, care_qp=care_qp, care=care if care_qp else Dm(0), care_disabled=care_disabled,
                         abroad=not d.get("citizenOrResident", True)))
    w2 = h.get("w2s", [])
    who = lambda w: bool(w.get("isSpouse", False))
    box1 = {sp: sum((D(w.get("box1", 0)) for w in w2 if who(w) == sp), Dm(0)) for sp in (False, True)}
    box10 = {sp: sum((D(w.get("box10", 0)) for w in w2 if who(w) == sp), Dm(0)) for sp in (False, True)}
    out = {"id": h["id"], "stops": []}
    # Form 2441 Part III and line 1e
    n_qp = sum(1 for d in deps if d["care_qp"])
    expenses = r0(sum((d["care"] for d in deps), Dm(0)))
    l12 = r0(box10[False] + box10[True])
    l18 = r0(box1[False]); l19 = r0(box1[True]) if mfj else l18
    l25 = min(max(min(l12, expenses, l18, l19), 0), Y.CARE_EXCLUSION)
    l26 = max(0, l12 - l25) if l12 > 0 else 0
    limit = 6000 if n_qp >= 2 else 3000
    l3 = min(max(limit - l25, 0), max(expenses - l25, 0)) if l12 > 0 else min(expenses, limit)
    l1z = r0(box1[False] + box1[True]) + l26
    agi = l1z + r0(sum((D(x) for x in h.get("interest", [])), Dm(0)))
    l4 = l18 + (l26 if box10[True] == 0 else 0)
    l5 = (l19 + (l26 if box10[False] == 0 else 0)) if mfj else l4
    l6 = max(0, min(l3, l4, l5))
    any_care = expenses > 0 or l12 > 0
    line16 = h["line16"]; line18 = line16
    care_credit = min(r0(D(l6) * care_rate(agi, st)), line18) if any_care else 0
    # Schedule 8812
    n_ctc = sum(1 for d in deps if d["ctc"]); n_odc = sum(1 for d in deps if d["odc"])
    l8 = 2200 * n_ctc + 500 * n_odc
    over = max(0, agi - (400000 if mfj else 200000))
    l12s = max(0, l8 - math.ceil(over / 1000) * 50)
    l14 = min(l12s, max(0, line18 - care_credit)) if l8 else 0
    # EIC
    ei = l1z
    n = min(3, sum(1 for d in deps if d["eic"]))
    g = "mfj" if mfj else "other"
    tent = eic_lookup(ei, g, n)
    if agi != ei and agi >= Y.EIC_START[g][n]: tent = min(tent, eic_lookup(agi, g, n))
    invest = r0(sum((D(x) for x in h.get("interest", [])), Dm(0)))
    eligible = a["eicFilerConditions"] and st != "mfs" and invest <= Y.EIC_INVEST and (n > 0 or a["eicChildlessAgeHome"])
    eic = tent if eligible else 0
    if st == "mfs" and n > 0 and tent > 0: out["stops"].append("eicSeparatedSpouse")
    # ACTC
    l16a = max(0, l12s - l14); l16b = 1700 * n_ctc; l17 = min(l16a, l16b)
    l20 = r0(D(max(0, ei - 2500)) * D("0.15"))
    if l16b >= 5100 and l20 < l17:
        medicare = sum((D(w.get("box5", 0)) for w in w2), Dm(0))
        thr = {"mfj": 250000, "mfs": 125000}.get(st, 200000)
        amt7 = r0(max(Dm(0), medicare - thr) * D("0.009"))
        withheld_extra = max(Dm(0), sum((D(w.get("box6", 0)) for w in w2), Dm(0)) - medicare * D("0.0145"))
        l21 = r0(sum((D(w.get("box4", 0)) + D(w.get("box6", 0)) for w in w2), Dm(0)) + amt7 - r0(withheld_extra))
        ss_excess = sum(max(Dm(0), sum((min(D(w.get("box4", 0)), D(Y.SS_MAX)) for w in w2 if who(w) == sp), Dm(0)) - D(Y.SS_MAX)) for sp in (False, True))
        l25s = max(0, l21 - (eic + r0(ss_excess)))
        l27 = min(l17, max(l20, l25s))
    else:
        l27 = min(l17, l20)
    if any(d["abroad"] for d in deps): out["stops"].append("dependentAbroad")
    if any_care and st == "mfs": out["stops"].append("careMarriedSeparate")
    if any(d["care_disabled"] for d in deps): out["stops"].append("careSpecialCases")
    if l26 > 0 and box10[False] > 0 and box10[True] > 0: out["stops"].append("careBenefitsBothSpouses")
    out.update(l1e=l26, care=care_credit, l8=l8, ctc=l14, actc=l27, eic=eic, l22=max(0, line18 - l14 - care_credit), n_ctc=n_ctc, n_odc=n_odc, n_eic=n)
    print(json.dumps(out))
