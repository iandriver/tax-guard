#!/usr/bin/env python3
"""Independent reference for layer 12 (1099-MISC, 1099-K, HSAs), written from Form 8889 and its instructions
(Line 3 rules 1-6, the Line 3 Limitation Chart and Worksheet, line 6 for spouses, the Additional Contribution
Amount Worksheet), the 1099-MISC and 1099-K recipient instructions and the Schedule 1 instructions. It shares no
code with the graph. JSON lines in, JSON lines out (amounts in cents-exact Decimal, printed as numbers).
Each case is one household: filingStatus, wages (total W-2 box 1), w2W {you, spouse} (code W), misc[], k1099[],
sa1099[], hsa[]. Output: per-HSA Form 8889 lines, Schedule 1 lines 8f/8i/8z/13, the 1099-K entry, Schedule 2
line 13c, line 25b from the 1099s, AGI, and the stops this reference expects."""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP
from ref_years import HSA_SELF, HSA_FAMILY
CATCH = Dm(1000)
c2 = lambda x: Dm(x).quantize(Dm("0.01"), ROUND_HALF_UP)
r0 = lambda x: Dm(x).quantize(Dm("1"), ROUND_HALF_UP)
d = lambda x: Dm(str(x or 0))

def form8889(h, married, emp, dists):
    """One person's Form 8889. emp = W-2 code W total; dists = that person's 1099-SAs."""
    o, stops = {}, []
    line2 = d(h.get("contributions"))
    has = line2 > 0 or emp > 0
    mS, mF = int(h.get("monthsSelfOnly", 0)), int(h.get("monthsFamily", 0))
    if not has: mS = mF = 0                     # no contributions: Part I has nothing to limit
    age55 = bool(h.get("age55OrOlder"))
    self_m = Dm(HSA_SELF) + (CATCH if age55 else 0)                        # chart: self-only month
    fam_m = Dm(HSA_FAMILY) + (CATCH if age55 and not married else 0)       # chart: family month
    total = mS + mF
    dec1 = total == 12 if not (0 < total < 12) else bool(h.get("eligibleOnDecember1"))
    famdec = (mF > 0) if (mS == 0 or mF == 0) else bool(h.get("familyOnDecember1"))
    lmr = bool(h.get("useLastMonthRule")) and dec1 and total < 12
    worksheet = c2((mS * self_m + mF * fam_m) / 12)
    full = fam_m if famdec else self_m
    if not has: line3 = Dm(0)
    elif total == 12 and (mS == 0 or mF == 0): line3 = fam_m if mF == 12 else self_m      # rule 3 (+ rule 6)
    elif total == 12: line3 = max(worksheet, full)                                        # rule 4
    elif lmr: line3 = full                                                                # rule 2
    else: line3 = worksheet                                                               # rule 5
    line5 = max(line3 - d(h.get("archerMsaContributions")), Dm(0))
    split = has and married and mF > 0 and bool(h.get("spouseHasSeparateHsa"))
    fam_all_year = mF == 12 or (lmr and famdec)
    if split and not fam_all_year: stops.append("/stopsHsaFamilySplitPartYear")
    if split: line6 = min(d(h["familyLimitShare"]), line5) if h.get("familyLimitShare") is not None else c2(line5 / 2)
    else: line6 = line5
    if has and married and age55 and mS > 0 and mF > 0: stops.append("/stopsHsaCatchUpCoverageChange")
    if not (married and age55): line7 = Dm(0)
    elif lmr: line7 = CATCH if famdec else Dm(0)
    else: line7 = c2(CATCH * mF / 12)
    line8 = line6 + line7
    line9, line10 = emp, d(h.get("fundingDistribution"))
    line12 = max(line8 - line9 - line10, Dm(0))
    line13 = min(line2, line12)
    if line2 - line13 > 0 and not h.get("excessWithdrawn"): stops.append("/stopsHsaExcess")
    if line9 > max(line8 - line10, Dm(0)): stops.append("/stopsHsaExcess")
    l14a = sum((d(s.get("box1")) for s in dists), Dm(0))
    l14b = d(h.get("rolledOver")) + sum((d(s.get("box1")) for s in dists if str(s.get("code")) == "2"), Dm(0))
    l14c = max(l14a - l14b, Dm(0))
    l16 = max(l14c - d(h.get("qualifiedMedicalExpenses")), Dm(0))
    l17b = c2(max(l16 - d(h.get("exceptedAmount")), Dm(0)) * Dm("0.2"))
    o.update(line3=line3, line6=line6, line7=line7, line8=line8, line9=line9, line12=line12, line13=line13, line14a=l14a, line14b=l14b, line16=l16, line17b=l17b)
    return o, sorted(set(stops))

for raw in sys.stdin:
    c = json.loads(raw)
    st = c["filingStatus"]; married = st in ("mfj", "mfs")
    out, stops = {"id": c["id"], "hsa": []}, set()
    for h in c.get("hsa", []):
        who = "spouse" if h.get("isSpouse") else "you"
        dists = [s for s in c.get("sa1099", []) if ("spouse" if s.get("isSpouse") else "you") == who]
        o, s = form8889(h, married, d(c["w2W"][who]), dists)
        out["hsa"].append({k: float(v) for k, v in o.items()}); stops |= set(s)
    hs = out["hsa"]
    s8f = r0(sum((d(x["line16"]) for x in hs), Dm(0)))
    s13 = r0(sum((d(x["line13"]) for x in hs), Dm(0)))
    s13c = r0(sum((d(x["line17b"]) for x in hs), Dm(0)))
    prize = other = Dm(0); wh = Dm(0)
    for m in c.get("misc", []):
        b3 = d(m.get("box3"))
        if m.get("box3Business"): pass
        elif m.get("box3PrizeOrAward"): prize += b3
        else: other += b3
        other += d(m.get("box8")); wh += d(m.get("box4"))
    other += sum((d(s.get("box2")) for s in c.get("sa1099", []) if str(s.get("code")) == "2"), Dm(0))
    entry = Dm(0)
    for k in c.get("k1099", []):
        wh += d(k.get("box4"))
        if not k.get("allBusiness"): entry += d(k.get("errorPart")) + d(k.get("personalLossPart"))
    s8i, s8z = r0(prize), r0(other)
    agi = d(c["wages"]) + s8f + s8i + s8z + d(c.get("scheduleC", 0)) - s13 - d(c.get("seHalf", 0))
    out.update(s8f=float(s8f), s8i=float(s8i), s8z=float(s8z), s13=float(s13), s13c=float(s13c), entry=float(r0(entry)), wh1099=float(r0(wh)),
               agi=float(agi), stops=sorted(stops))
    print(json.dumps(out))
