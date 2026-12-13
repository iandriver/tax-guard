# Layer 11 (family credits) param checks, run by check_params.py for both years (same names in scope).
import re as _re, subprocess as _sp
FAM, EIC, DC = P["family"], P["eic"], P["dependent_care"]
f8812, i8812 = " ".join(doc_pages(f"f1040s8812-{SUF}")), " ".join(doc_pages(f"i1040s8812-{SUF}"))
gi_ = " ".join(doc_pages(f"i1040gi-{SUF}"))
f2441 = " ".join(doc_pages(f"f2441-{SUF}"))
for name in ("qualifying_relative_income", "actc_earned_floor", "actc_three_children"):
    for doc in FAM[name]["sources"]:
        need(money(FAM[name]["value"]) in " ".join(doc_pages(doc)), f"family {name} {money(FAM[name]['value'])} in {doc}")
for doc, text, phrase in [
    (f"f1040s8812-{SUF}", f8812, f"Multiply line 4 by {money(FAM['ctc']['per_child'])}"),
    (f"i1040s8812-{SUF}", i8812, f"{money(FAM['ctc']['per_child'])}"),
    (f"f1040s8812-{SUF}", f8812, f"Multiply line 6 by {money(FAM['odc']['per_dependent'])}"),
    (f"f1040s8812-{SUF}", f8812, f"Married filing jointly-{money(FAM['ctc_phaseout']['mfj'])}"),
    (f"f1040s8812-{SUF}", f8812, f"All other filing statuses-{money(FAM['ctc_phaseout']['other'])}"),
    (f"f1040s8812-{SUF}", f8812, f"Multiply line 10 by {FAM['ctc_phaseout_rate']['rate']*100:g}% ({FAM['ctc_phaseout_rate']['rate']:.2f})"),
    (f"f1040s8812-{SUF}", f8812, f"x {money(FAM['ctc']['refundable_per_child'])}"),
    (f"f1040s8812-{SUF}", f8812, f"more than {money(FAM['actc_earned_floor']['value'])}"),
    (f"f1040s8812-{SUF}", f8812, f"{FAM['actc_rate']['rate']*100:g}% ({FAM['actc_rate']['rate']:.2f})"),
    (f"f1040s8812-{SUF}", f8812, f"{money(FAM['actc_three_children']['value'])} or more"),
    (f"f1040s8812-{SUF}", f8812, f"under age {FAM['ctc_age']['under']}"),
    (f"i1040gi-{SUF}", gi_, f"Is your investment income more than {money(EIC['investment_income_limit']['value'])}?"),
    (f"i1040gi-{SUF}", gi_, f"at least age {EIC['childless_age']['min']} but under age {EIC['childless_age']['max']}"),
    (f"f2441-{SUF}", f2441, f"Don't enter more than {money(DC['expense_limit']['one'])} if you had one qualifying person or {money(DC['expense_limit']['two'])} if you had two or more persons"),
    (f"f2441-{SUF}", f2441, f"Enter {money(DC['benefit_exclusion']['value'])} ({money(DC['benefit_exclusion']['mfs'])} if married filing separately"),
]:
    need(phrase in text, f"family: '{phrase}' in {doc}")
need(FAM["actc_three_children"]["value"] == 3 * FAM["ctc"]["refundable_per_child"], "family: line 20 test amount is 3 x the refundable amount per child")
for doc in EIC["investment_income_limit"]["sources"]:
    need(money(EIC["investment_income_limit"]["value"]) in " ".join(doc_pages(doc)), f"eic investment limit in {doc}")
# EIC: every amount in the revenue procedure; completed amounts in the 1040 instructions' Step 1; amounts agree arithmetically
rp_ = " ".join(doc_pages(EIC["sources"][0]))
for key in ("earned_amount", "max_credit", "threshold_mfj", "completed_mfj", "threshold_other", "completed_other"):
    for k, v in enumerate(EIC[key]):
        need(money(v) in rp_, f"eic {key}[{k}] {money(v)} in {EIC['sources'][0]}")
for k in range(4):
    need(f"less than {money(EIC['completed_other'][k])} ({money(EIC['completed_mfj'][k])} if married filing jointly)" in gi_, f"eic completed amounts for {k} children in i1040gi-{SUF} Step 1")
    need(abs(EIC["credit_rate"][k] * EIC["earned_amount"][k] - EIC["max_credit"][k]) <= 1, f"eic {k} children: max credit = rate x earned income amount (within $1)")
    for st in ("mfj", "other"):
        c = EIC[f"threshold_{st}"][k] + EIC["max_credit"][k] / EIC["phaseout_rate"][k]
        need(abs(c - EIC[f"completed_{st}"][k]) <= 1, f"eic {k} children {st}: completed = threshold + max / phase-out rate (within $1)")
# Form 2441 line 8: every row of the IRS table matches the schedule built from params
def dc_rate(agi, st):
    R = DC["rate"]; r = R["start"]
    if agi > R["first_threshold"]:
        r = max(R["middle"], R["start"] - 0.01 * -(-(agi - R["first_threshold"]) // R["first_step"]))
    t2, s2 = R["second_threshold"][st], R["second_step"][st]
    if agi > t2 and agi > R["first_threshold"] + (R["start"] - R["middle"]) / 0.01 * R["first_step"] or (R["start"] == R["middle"] and agi > t2):
        r = max(R["floor"], R["middle"] - 0.01 * -(-(agi - max(t2, R["first_threshold"])) // s2))
    return round(r, 2)
tdoc = f"i2441-{SUF}" if YEAR == "2026" else f"f2441-{SUF}"
lay = _sp.run(["pdftotext", "-layout", str(SRC / manifest[tdoc]["versions"][-1]["file"]), "-"], capture_output=True, text=True).stdout
rows = _re.findall(r"\$?([\d,]+)\s*[—–-]\s*\$?([\d,]+|No limit)\s+\.(\d\d)", lay)
cols = {"mfj": [], "other": []}
if YEAR == "2026":   # two columns per printed line: joint, then all others
    for i, r in enumerate(rows):
        cols["mfj" if i % 2 == 0 else "other"].append(r)
else:
    cols["mfj"] = cols["other"] = rows
for st, rr in cols.items():
    bad = [r for r in rr if dc_rate((int(r[1].replace(",", "")) if r[1] != "No limit" else 10**7) - 0.5, st) != int(r[2]) / 100
           or (int(r[0].replace(",", "")) > 0 and dc_rate(int(r[0].replace(",", "")) + 0.5, st) != int(r[2]) / 100)]
    need(len(rr) >= 15 and not bad, f"dependent care line 8 table, {st}: {len(rr)} rows read, {len(bad)} disagree with params {bad[:2]}")
