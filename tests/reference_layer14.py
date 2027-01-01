#!/usr/bin/env python3
"""
Independent reference for Form 8960 (individuals) and Form 6251 lines 1a-11 and Part III (lines 12-40),
tax years 2026 and 2025, common case. Typed from the form and instruction text (f8960/i8960, f6251/i6251
2026 drafts and 2025 finals, Rev. Procs. 2025-32 / 2024-40), not from the project's graph or params/.
Pure Python, no imports outside the standard library.

Reads JSON lines on stdin, one household per line; writes one JSON line per household:
  {"id", "f8960": {line: amount}, "f6251": {line: amount}, "notes": [...]}

Input fields (dollars; missing = 0 / false):
  id, year (2026|2025), filing_status (single|mfj|mfs|hoh|qss)
  agi                  Form 1040 line 11b (= NIIT MAGI here: no Form 2555, no CFC/PFIC)
  line14               Form 1040 line 14 (12e + 12f + 13a + 13b), deductions as filed
  senior_deduction     Schedule 1-A line 43 (2026) / line 37 (2025), enhanced deduction for seniors
  itemizes             true if Schedule A filed
  schA_line7           Schedule A line 7 taxes (used on 6251 line 2a when itemizing)
  line12e              Form 1040 line 12e (standard deduction, used on line 2a when not itemizing)
  pab_interest         1099-INT box 9 + 1099-DIV box 13 (line 2g)
  iso_lots             [{shares, price_paid_per_share, fmv_per_share, sold_same_year}] (line 2i).
                       fmv_per_share = FMV when the shares first became transferable / vested
                       (Form 3921 box 4 when that is the exercise date). price includes any amount paid for the option.
  taxable_interest     Form 1040 line 2b           ordinary_dividends  Form 1040 line 3b
  qualified_dividends  Form 1040 line 3a           line7a              Form 1040 line 7a (capital gain or loss)
  schD_line15, schD_line16   Schedule D lines (omit both when no Schedule D: capital gain distributions only)
  regular_tax          Form 1040 line 16            sch2_line1z         Schedule 2 line 1z
  foreign_tax_credit   Schedule 3 line 1 (election without Form 1116; AMTFTC is the same)
  NIIT Part II (optional): investment_interest (9a, Schedule A line 9), line9b (state/local/foreign tax
  allocable to NII) or line9b_ratio_of (an income tax amount to allocate by line 8 / AGI),
  itemized_subject_to_68 (total itemized deductions before the 2026 section 68 limit)
Rounding: whole dollars, half up, on lines that multiply by a rate (6251 lines 7, 18, 31, 34, 37, 39;
8960 line 17) and on the exemption; everything else is exact.
"""
import json, sys
from decimal import Decimal as D, ROUND_HALF_UP

def r0(x): return int(D(str(x)).quantize(D("1"), rounding=ROUND_HALF_UP))

# Typed from the 2026 draft Form 6251 / instructions / Rev. Proc. 2025-32 and the 2025 final versions / Rev. Proc. 2024-40.
YEARS = {
    2026: dict(
        exemption={"single": 90100, "hoh": 90100, "mfj": 140200, "qss": 140200, "mfs": 70100},
        phase_start={"single": 500000, "hoh": 500000, "mfj": 1000000, "qss": 1000000, "mfs": 500000},
        phase_rate=D("0.50"),
        mfs_add_start=640200, mfs_add_max=70100,
        brk=244500, brk_mfs=122250, sub=4890, sub_mfs=2445,
        zero_max={"mfj": 98900, "qss": 98900, "single": 49450, "mfs": 49450, "hoh": 66200},
        fifteen_max={"single": 545500, "mfs": 306850, "mfj": 613700, "qss": 613700, "hoh": 579600},
        sec68={"mfj": 768700, "qss": 768700, "single": 640600, "hoh": 640600, "mfs": 384350}, sec68_rate=D("0.054"),
    ),
    2025: dict(
        exemption={"single": 88100, "hoh": 88100, "mfj": 137000, "qss": 137000, "mfs": 68500},
        phase_start={"single": 626350, "hoh": 626350, "mfj": 1252700, "qss": 1252700, "mfs": 626350},
        phase_rate=D("0.25"),
        mfs_add_start=900350, mfs_add_max=68500,
        brk=239100, brk_mfs=119550, sub=4782, sub_mfs=2391,
        zero_max={"mfj": 96700, "qss": 96700, "single": 48350, "mfs": 48350, "hoh": 64750},
        fifteen_max={"single": 533400, "mfs": 300000, "mfj": 600050, "qss": 600050, "hoh": 566700},
        sec68=None, sec68_rate=None,                 # section 68 suspended for 2025
    ),
}
NIIT_THRESHOLD = {"mfj": 250000, "qss": 250000, "mfs": 125000, "single": 200000, "hoh": 200000}

def amt_rate_tax(x, st, Y):
    """'If line N is $244,500 or less ... multiply by 26%. Otherwise, multiply by 28% and subtract $4,890'."""
    brk, sub = (Y["brk_mfs"], Y["sub_mfs"]) if st == "mfs" else (Y["brk"], Y["sub"])
    x = D(x)
    return r0(x * D("0.26")) if x <= brk else r0(x * D("0.28") - sub)

def form8960(h):
    st, year = h["filing_status"], h["year"]; Y = YEARS[year]; g = lambda k: D(str(h.get(k, 0) or 0))
    L = {}
    L["1"] = g("taxable_interest"); L["2"] = g("ordinary_dividends"); L["3"] = D(0); L["4c"] = D(0)
    L["5a"] = g("line7a"); L["5b"] = D(0); L["5c"] = D(0); L["5d"] = L["5a"] + L["5b"] + L["5c"]
    L["6"] = D(0); L["7"] = D(0)
    L["8"] = L["1"] + L["2"] + L["3"] + L["4c"] + L["5d"] + L["6"] + L["7"]
    a9 = g("investment_interest")
    b9 = g("line9b")
    if h.get("line9b_ratio_of") and g("agi") > 0:            # reasonable method: line 8 / AGI
        b9 = g("line9b_ratio_of") * max(D(0), L["8"]) / g("agi")
    # 2026: Lines 9 and 10 Section 68 Limitation Worksheet
    if Y["sec68"] and h.get("itemizes") and (a9 or b9):
        ws1 = D(str(h["taxable_income_plus_itemized"]))
        ws3 = max(D(0), ws1 - Y["sec68"][st])
        if ws3 > 0:
            ws6 = a9 + b9; ws7 = g("itemized_subject_to_68")
            ws9 = min(ws3, ws7) * Y["sec68_rate"]
            ws10 = ws7 - ws9                            # December 14, 2026 draft: what is left of all itemized deductions
            ws11 = min(ws6, ws10)                       # caps the NII share (the instructions' example, Terry: 77,000 stays 77,000)
            keep = ws11 / ws6
            a9, b9 = a9 * keep, b9 * keep
            L["s68_reduction"] = ws9; L["s68_allocated"] = ws11
    L["9a"] = a9; L["9b"] = b9; L["9c"] = D(0); L["9d"] = a9 + b9; L["10"] = D(0); L["11"] = L["9d"] + L["10"]
    L["12"] = max(D(0), L["8"] - L["11"])
    L["13"] = g("agi"); L["14"] = D(NIIT_THRESHOLD[st])
    L["15"] = max(D(0), L["13"] - L["14"]); L["16"] = min(L["12"], L["15"])
    L["17"] = r0(L["16"] * D("0.038"))
    return L

def form6251(h, notes):
    st, year = h["filing_status"], h["year"]; Y = YEARS[year]; g = lambda k: D(str(h.get(k, 0) or 0))
    L = {}
    L["1a"] = g("line14") - g("senior_deduction")
    L["1b"] = g("agi") - L["1a"]                              # may be negative
    L["2a"] = g("schA_line7") if h.get("itemizes") else g("line12e")
    L["2g"] = g("pab_interest")
    iso = D(0)
    for lot in h.get("iso_lots", []):
        if lot.get("sold_same_year"): continue                # same treatment for regular tax and AMT
        iso += max(D(0), D(str(lot["shares"])) * (D(str(lot["fmv_per_share"])) - D(str(lot["price_paid_per_share"]))))
    L["2i"] = D(r0(iso))                                    # whole dollars, as the graph enters line 2i
    L["4"] = L["1b"] + L["2a"] + L["2g"] + L["2i"]           # lines 2b-2f, 2h, 2j-2t, 3: stops
    if st == "mfs" and L["4"] > Y["mfs_add_start"]:
        add = min(D(Y["mfs_add_max"]), Y["phase_rate"] * (L["4"] - Y["mfs_add_start"]))
        L["4_mfs_addition"] = add; L["4"] += add
    # line 5: chart, or Exemption Worksheet when line 4 is over the phaseout start
    E = D(Y["exemption"][st])
    L["5"] = D(r0(max(D(0), E - Y["phase_rate"] * max(D(0), L["4"] - Y["phase_start"][st]))))
    L["6"] = max(D(0), L["4"] - L["5"])
    ti = max(D(0), g("agi") - g("line14"))                    # Form 1040 line 15
    qd = g("qualified_dividends")
    if "schD_line15" in h or "schD_line16" in h:
        l15, l16 = g("schD_line15"), g("schD_line16")
        cg = min(l15, l16) if (l15 > 0 and l16 > 0) else D(0)
        part3 = qd > 0 or (l15 > 0 and l16 > 0)
    else:
        cg = max(D(0), g("line7a")); part3 = qd > 0 or cg > 0
    if L["6"] <= 0:
        L["7"] = D(0)
    elif part3:
        P = {}
        P["12"] = L["6"]
        P["13"] = qd + cg                                     # QDCGT line 4 (AMT version = regular here)
        P["14"] = D(0)                                        # Schedule D Tax Worksheet not used (stop)
        P["15"] = P["13"]
        P["16"] = min(P["12"], P["15"]); P["17"] = P["12"] - P["16"]
        P["18"] = D(amt_rate_tax(P["17"], st, Y))
        P["19"] = D(Y["zero_max"][st])
        P["20"] = max(D(0), ti - (qd + cg))                   # QDCGT line 5, or line 15 (0) if no worksheet
        P["21"] = max(D(0), P["19"] - P["20"])
        P["22"] = min(P["12"], P["13"]); P["23"] = min(P["21"], P["22"]); P["24"] = P["22"] - P["23"]
        P["25"] = D(Y["fifteen_max"][st]); P["26"] = P["21"]; P["27"] = P["20"]
        P["28"] = P["26"] + P["27"]; P["29"] = max(D(0), P["25"] - P["28"])
        P["30"] = min(P["24"], P["29"]); P["31"] = D(r0(P["30"] * D("0.15"))); P["32"] = P["23"] + P["30"]
        if P["32"] != P["12"]:
            P["33"] = P["22"] - P["32"]; P["34"] = D(r0(P["33"] * D("0.20")))
        else:
            P["33"] = P["34"] = D(0)
        P["37"] = D(0)                                        # line 14 is zero: skip 35-37
        P["38"] = P["18"] + P["31"] + P["34"] + P["37"]
        P["39"] = D(amt_rate_tax(P["12"], st, Y))
        P["40"] = min(P["38"], P["39"])
        L.update(P); L["7"] = P["40"]
    else:
        L["7"] = D(amt_rate_tax(L["6"], st, Y))
    L["10"] = max(D(0), g("regular_tax") + g("sch2_line1z") - g("foreign_tax_credit"))
    L["8"] = min(g("foreign_tax_credit"), L["7"]) if L["10"] < L["7"] else D(0)
    L["9"] = L["7"] - L["8"]
    L["11"] = max(D(0), L["9"] - L["10"])
    if L["11"] > 0 and L["2i"] > 0:
        notes.append("AMT includes ISO deferral item: keep Form 6251; Form 8801 credit may apply in later years; "
                     "record AMT basis = regular basis + line 2i per lot")
    if L["11"] > 0 and not h.get("itemizes"):
        notes.append("Owes AMT with the standard deduction: check whether itemizing lowers regular tax + AMT")
    return L

def fmt(L): return {k: (int(v) if D(v) == D(v).to_integral_value() else float(round(D(v), 2))) for k, v in L.items()}

if __name__ == "__main__":
    for line in sys.stdin:
        if not line.strip(): continue
        h = json.loads(line); notes = []
        out = {"id": h.get("id"), "f8960": fmt(form8960(h))}
        if not h.get("niit_only"): out["f6251"] = fmt(form6251(h, notes))
        out["notes"] = notes
        print(json.dumps(out))
