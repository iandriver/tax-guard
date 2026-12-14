#!/usr/bin/env python3
"""
Independent reference for layers 17-19, tax years 2026 and 2025, common case. Typed from the form and
instruction text (Form 8801 2026/2025 and instructions; Form 5329 and instructions, Pub. 590-A Worksheet 2-2;
Schedule E, Form 8582 and instructions), not from the project's graph or params/. Standard library only.

Reads JSON lines on stdin, one household per line, writes one JSON line per household:
  {"id", "f8801": {line: amount} | null, "f5329": {"you": {...}, "spouse": {...}}, "sche": {...}}

Input fields (dollars; missing = 0 / false):
  id, year, filing_status, mfs_lived_with_spouse
  f8801: {prior_status, l1b, l2a, l2b, l2c, l2d, l2e, l2g, l2h, l10, l11, ftc, carry, q4, q5,
          line16, line19, sch3_123, tmt}     (line16 .. tmt: this year's Form 1040 line 16, line 19,
                                            Schedule 3 lines 1-3 total, Form 6251 line 9)
  f5329: {"you"|"spouse": {early: [{taxable, exception, simple}], roth_line1, trad, roth, trad_wd, roth_wd,
          prior_trad, trad_dist, prior_returned, prior_roth, roth_dist, age50, comp, trad_value, roth_value,
          hsa_limit_room, hsa_taxable, hsa_excess_kept, prior_hsa, hsa_value, rmd_req, rmd_taken, rmd_corrected}}
          plus roth_magi (Pub. 590-A Worksheet 2-1 line 10)
  rentals: [{type, rents, royalties, expenses, prior, fair_days, personal_days}], magi_8582 (line 6)
Rounding: Form 8801 lines 11, 33, 46, 49, 54 whole dollars, half up. Form 5329 rates kept in cents (Schedule 2
rounds). Worksheet 2-2 line 5 to 3 places, half up; line 8 up to $10. Form 8582 Parts VI-VII to the cent.
"""
import json, sys
from decimal import Decimal as D, ROUND_HALF_UP, ROUND_HALF_EVEN, ROUND_CEILING

def r0(x): return D(str(x)).quantize(D("1"), rounding=ROUND_HALF_UP)
def cents(x): return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_EVEN)

# Form 8801: LAST year's AMT amounts as printed on this year's form (2026 form: 2025 amounts; 2025 form: 2024 amounts)
F8801 = {
    2026: dict(ex={"mfj": 137000, "single": 88100, "hoh": 88100, "mfs": 68500}, po={"mfj": 1252700, "single": 626350, "hoh": 626350, "mfs": 626350},
               brk=(239100, 119550), sub=(4782, 2391), zero={"mfj": 96700, "single": 48350, "mfs": 48350, "hoh": 64750},
               fifteen={"single": 533400, "mfs": 300000, "mfj": 600050, "hoh": 566700}),
    2025: dict(ex={"mfj": 133300, "single": 85700, "hoh": 85700, "mfs": 66650}, po={"mfj": 1218700, "single": 609350, "hoh": 609350, "mfs": 609350},
               brk=(232600, 116300), sub=(4652, 2326), zero={"mfj": 94050, "single": 47025, "mfs": 47025, "hoh": 63000},
               fifteen={"single": 518900, "mfs": 291850, "mfj": 583750, "hoh": 551350}),
}
# Form 5329 / Pub. 590-A
IRA = {2026: dict(limit=7500, limit50=8600, start={"joint": 242000, "other": 153000}, end={"joint": 252000, "other": 168000}),
       2025: dict(limit=7000, limit50=8000, start={"joint": 236000, "other": 150000}, end={"joint": 246000, "other": 165000})}


def f8801(h):
    a = h["f8801"]; c = F8801[h["year"]]
    st = {"qss": "mfj"}.get(a.get("prior_status"), a.get("prior_status"))
    g = lambda k: D(str(a.get(k, 0)))
    mfs = st == "mfs"
    L = {}
    L[1] = g("l1b") + g("l2e")
    L[2] = sum(g(k) for k in ("l2a", "l2b", "l2c", "l2d", "l2g", "l2h"))
    L[3] = D(0)
    L[4] = L[1] + L[2] + L[3]
    L[5] = D(c["ex"][st]); L[6] = D(c["po"][st])
    L[7] = max(L[4] - L[6], D(0)); L[8] = L[7] * D("0.25"); L[9] = max(L[5] - L[8], D(0))
    L[10] = max(L[4] - L[9], D(0))
    brk, sub = (c["brk"][1], c["sub"][1]) if mfs else (c["brk"][0], c["sub"][0])
    rate = lambda x: D(0) if x <= 0 else r0(x * D("0.26")) if x <= brk else r0(x * D("0.28") - sub)
    if g("q4") > 0:   # Part III, QDCGT worksheet used last year
        L[27] = L[10]; L[28] = g("q4"); L[30] = L[28]; L[31] = min(L[27], L[30]); L[32] = L[27] - L[31]; L[33] = rate(L[32])
        L[34] = D(c["zero"][st]); L[35] = g("q5"); L[36] = max(L[34] - L[35], D(0)); L[37] = min(L[27], L[28]); L[38] = min(L[36], L[37])
        L[39] = L[37] - L[38]; L[40] = D(c["fifteen"][st]); L[41] = L[36]; L[42] = g("q5"); L[43] = L[41] + L[42]; L[44] = max(L[40] - L[43], D(0))
        L[45] = min(L[39], L[44]); L[46] = r0(L[45] * D("0.15")); L[47] = L[38] + L[45]; L[48] = max(L[37] - L[47], D(0)); L[49] = r0(L[48] * D("0.20"))
        L[53] = L[33] + L[46] + L[49]; L[54] = rate(L[27]); L[55] = min(L[53], L[54]); L[11] = L[55]
    else:
        L[11] = rate(L[10])
    L[12] = g("ftc"); L[13] = max(L[11] - L[12], D(0)); L[14] = g("l10"); L[15] = max(L[13] - L[14], D(0))
    L[16] = g("l11"); L[17] = L[15]; L[18] = L[16] - L[17]; L[19] = g("carry"); L[20] = D(0); L[21] = L[18] + L[19] + L[20]
    L[22] = max(g("line16") - g("line19") - g("sch3_123"), D(0)); L[23] = g("tmt"); L[24] = max(L[22] - L[23], D(0))
    L[25] = D(0) if L[21] <= 0 else min(L[21], L[24]); L[26] = D(0) if L[21] <= 0 else L[21] - L[25]
    return {str(k): float(v) for k, v in L.items()}


def f5329(h, p, other):
    y = IRA[h["year"]]; fs = h["filing_status"]
    joint = fs in ("mfj", "qss"); together = fs == "mfs" and h.get("mfs_lived_with_spouse")
    g = lambda k, q=p: D(str(q.get(k, 0)))
    L = {}
    early = p.get("early", [])
    L["1"] = g("roth_line1") + sum(D(str(e["taxable"])) for e in early)
    L["2"] = min(sum(D(str(min(e.get("exception", 0), e["taxable"]))) for e in early) + g("roth_exception"), L["1"])
    L["3"] = L["1"] - L["2"]
    simple = min(sum(max(D(str(e["taxable"])) - D(str(min(e.get("exception", 0), e["taxable"]))), D(0)) for e in early if e.get("simple")), L["3"])
    L["4"] = L["3"] * D("0.10") + simple * D("0.15")
    lim = D(y["limit50"] if p.get("age50") else y["limit"])
    comp = max(g("comp") + g("comp", other) - g("trad", other) - g("roth", other), D(0)) if fs == "mfj" else g("comp")
    tlim = min(lim, comp)
    L["10"] = max(tlim - g("trad") - g("roth"), D(0)); L["11"] = g("trad_dist"); L["12"] = g("prior_returned"); L["13"] = L["10"] + L["11"] + L["12"]
    L["9"] = g("prior_trad"); L["14"] = max(L["9"] - L["13"], D(0))
    L["15"] = max(max(g("trad") - tlim, D(0)) - g("trad_wd"), D(0)); L["16"] = L["14"] + L["15"]
    L["17"] = min(L["16"], g("trad_value")) * D("0.06")
    # Roth limit: Worksheet 2-2
    magi = D(str(h.get("roth_magi", 0)))
    start = D(0) if together else D(y["start"]["joint" if joint else "other"])
    end = D(10000) if together else D(y["end"]["joint" if joint else "other"])
    rng = D(10000) if (joint or together) else D(15000)
    l6 = min(lim, comp)
    if magi < start or (together and magi <= 0):
        base = l6
    elif magi >= end:
        base = D(0)
    else:
        l5 = min((max(magi - start, D(0)) / rng).quantize(D("0.001"), rounding=ROUND_HALF_UP), D(1))
        l7 = l6 * l5
        base = max(((l6 - l7) / 10).to_integral_value(rounding=ROUND_CEILING) * 10, D(200))
    rlim = max(min(base, l6 - g("trad")), D(0))
    L["rothLimit"] = rlim
    L["19"] = max(rlim - g("roth"), D(0)); L["20"] = g("roth_dist"); L["21"] = L["19"] + L["20"]; L["18"] = g("prior_roth"); L["22"] = max(L["18"] - L["21"], D(0))
    L["23"] = max(max(g("roth") - rlim, D(0)) - g("roth_wd"), D(0)); L["24"] = L["22"] + L["23"]; L["25"] = min(L["24"], g("roth_value")) * D("0.06")
    L["42"] = g("prior_hsa"); L["43"] = g("hsa_limit_room"); L["44"] = g("hsa_taxable"); L["45"] = L["43"] + L["44"]; L["46"] = max(L["42"] - L["45"], D(0))
    L["47"] = g("hsa_excess_kept"); L["48"] = L["46"] + L["47"]; L["49"] = min(L["48"], g("hsa_value")) * D("0.06")
    short = max(g("rmd_req") - g("rmd_taken"), D(0))
    L["55"] = short * (D("0.10") if p.get("rmd_corrected") else D("0.25"))
    return {k: float(v) for k, v in L.items()}


def sche(h):
    fs = h["filing_status"]; together = fs == "mfs" and h.get("mfs_lived_with_spouse"); apart = fs == "mfs" and not together
    props = []
    for r in h.get("rentals", []):
        typ = r["type"]; home = typ != 6 and r.get("personal_days", 0) > 14 and r.get("personal_days", 0) * 10 > r.get("fair_days", 0)
        excluded = home and r.get("fair_days", 0) < 15
        rents = D(0) if excluded else D(str(r.get("rents", 0))); roy = D(0) if excluded else D(str(r.get("royalties", 0)))
        exp = D(0) if excluded else D(str(r.get("expenses", 0)))
        l21 = rents + roy - exp
        rental = typ != 6 and not excluded
        a = max(l21, D(0)) if rental else D(0); b = max(-l21, D(0)) if rental else D(0); c = D(str(r.get("prior", 0))) if rental else D(0)
        props.append(dict(typ=typ, l21=l21, rental=rental, a=a, b=b, c=c, e=max(-(a - b - c), D(0))))
    l1d = sum(p["a"] - p["b"] - p["c"] for p in props)
    loss = l1d < 0
    l4 = -l1d if loss else D(0)
    l5 = D(75000) if apart else D(150000)
    l6 = max(D(str(h.get("magi_8582", 0))), D(0))
    l7 = max(l5 - l6, D(0)); l8 = min(l7 * D("0.5"), D(12500) if apart else D(25000))
    l9 = D(0) if (not loss or together) else min(l4, l8)
    tot_e = sum(p["e"] for p in props)
    for p in props:
        p["special"] = cents(l9 * p["e"] / tot_e) if p["e"] > 0 and tot_e > 0 else D(0)
        p["after"] = p["e"] - p["special"]
    tot_after = sum(p["after"] for p in props); unallowed_total = max(l4 - l9, D(0)) if loss else D(0)
    out = []
    for p in props:
        p["unallowed"] = cents(unallowed_total * p["after"] / tot_after) if p["after"] > 0 and tot_after > 0 else D(0)
        p["allowed"] = max(p["b"] + p["c"] - p["unallowed"], D(0))
        p["l22"] = -p["allowed"] if p["rental"] else D(0)
        out.append({"line21": float(p["l21"]), "line22": float(p["l22"]), "unallowed": float(p["unallowed"])})
    l24 = sum(max(p["l21"], D(0)) for p in props)
    l25 = -sum(max(-p["l21"], D(0)) for p in props if p["typ"] == 6) - sum(p["allowed"] for p in props)
    return {"properties": out, "line9": float(l9), "line24": float(l24), "line25": float(l25), "line26": float(l24 + l25),
            "carryforward": float(sum(p["unallowed"] for p in props))}


for line in sys.stdin:
    if not line.strip():
        continue
    h = json.loads(line)
    res = {"id": h["id"], "f8801": f8801(h) if h.get("f8801") else None}
    if h.get("f5329"):
        ppl = h["f5329"]
        res["f5329"] = {w: f5329(h, ppl[w], ppl.get("spouse" if w == "you" else "you", {})) for w in ppl}
    if h.get("rentals"):
        res["sche"] = sche(h)
    print(json.dumps(res))
