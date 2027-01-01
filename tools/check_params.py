#!/usr/bin/env python3
"""
Check 2 (two-source match): every dollar amount in params/ty<year>.yaml must be
printed in two independent IRS documents, and where the two documents encode
the same rule differently, the encodings must agree arithmetically.
Exit code 1 on any mismatch. Usage: check_params.py [2026|2025] (default 2026).
"""
import json, sys
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_quotes import pages, SRC, ROOT

manifest = json.loads((SRC / "manifest.json").read_text())
YEAR = sys.argv[1] if len(sys.argv) > 1 else "2026"
P = yaml.safe_load((ROOT / "params" / f"ty{YEAR}.yaml").read_text())
fails = 0


def ed(base):
    """The edition of a document for this tax year: the final when it is pinned, else the draft."""
    return f"{base}-{YEAR}" if f"{base}-{YEAR}" in manifest else f"{base}-draft"


def doc_pages(doc):
    return pages(SRC / manifest[doc]["versions"][-1]["file"])


def money(x, cents=False):
    return f"${x:,.2f}" if cents else f"${x:,.0f}" if float(x).is_integer() else f"${x:,.2f}"


def page_with(doc, heading):
    for i, p in enumerate(doc_pages(doc)):
        if heading in p:
            return i, p
    raise SystemExit(f"heading not found in {doc}: {heading}")


def need(cond, msg):
    global fails
    print(("ok    " if cond else "FAIL  ") + msg)
    fails += not cond


# Brackets: Rev. Proc. tables vs. Tax Computation Worksheet
A, B = P["brackets"]["sources"]["A"], P["brackets"]["sources"]["B"]
i401, _ = page_with(A, "Tax Rate Tables. For taxable years")   # section 4.01 and the two pages after it
rp_text = " ".join(doc_pages(A)[i401:i401 + 3])
_, tcw = page_with(B, f"{YEAR} Tax Computation Worksheet-Line 16")
for status in ("single", "mfj", "mfs", "hoh"):
    rows = P["brackets"][status]
    for i, r in enumerate(rows):
        if r["floor"]:
            need(money(r["floor"]) in rp_text, f"{status} floor {money(r['floor'])} in {A}")
            need(money(r["base"]) in rp_text, f"{status} base {money(r['base'])} in {A}")
        if i + 1 < len(rows):   # continuity: next base = base + rate * width
            nb = r["base"] + r["rate"] * (rows[i + 1]["floor"] - r["floor"])
            need(abs(nb - rows[i + 1]["base"]) < 0.005, f"{status} bracket {i+1} base continuity {nb:.2f}")
        if "subtraction" in r:
            need(money(r["subtraction"], cents=True).replace("$", "$ ") in tcw or money(r["subtraction"], cents=True) in tcw,
                 f"{status} subtraction {r['subtraction']:,.2f} in {B} worksheet")
            implied = r["rate"] * r["floor"] - r["base"]
            need(abs(implied - r["subtraction"]) < 0.005,
                 f"{status} {int(r['rate']*100)}%: {A} implies subtraction {implied:,.2f}, {B} prints {r['subtraction']:,.2f}")

# Capital gains breakpoints: Rev. Proc. 4.03 vs. QDCGT worksheet
A, B = P["capital_gains"]["sources"]["A"], P["capital_gains"]["sources"]["B"]
_, rp_cg = page_with(A, "Maximum Capital Gains Rate (")
_, ws = page_with(B, "Qualified Dividends and Capital Gain Tax Worksheet-Line 16 Keep")
for key in ("zero_rate_max", "fifteen_rate_max"):
    for status, v in P["capital_gains"][key].items():
        need(money(v) in rp_cg and money(v) in ws, f"{key} {status} {money(v)} in {A} and {B}")

# Simple thresholds
for name, t in P["thresholds"].items():
    vals = [v for k, v in t.items() if k != "sources"]
    for doc in t["sources"]:
        text = " ".join(doc_pages(doc))
        for v in vals:
            need(money(v) in text, f"{name} {money(v)} in {doc}")

# Deductions (layer 3): every dollar amount in both named documents
def fmt(v):
    return f"{v:.1%}".replace(".0%", "%") if isinstance(v, float) and v < 1 else money(v)
for name, t in [*P["deductions"].items(), *P["wages"].items(), *P["retirement"].items(), *P["social_security"].items(), *P["schedule_1a"].items(), *P["ira"].items(), *P["self_employment"].items(), *P["schedule_c"].items()]:
    if "sources" not in t:
        continue
    vals = [v for k, v in t.items() if k != "sources" and not (isinstance(v, float) and v < 1)]
    for doc in t["sources"]:
        text = " ".join(doc_pages(doc))
        for v in sorted(set(vals)):
            need(money(v) in text, f"{name} {money(v)} in {doc}")
if YEAR == "2026":
    # Social Security (layer 6): the amounts must sit next to the words that say which filer they belong to,
    # because round numbers like $20,000 appear elsewhere in both documents.
    SSP = P["social_security"]
    gi, p915 = " ".join(doc_pages("i1040gi-draft")), " ".join(doc_pages("p915-2026"))
    for doc, text, phrase in [
        ("i1040gi-draft", gi, f"Married filing jointly, enter {money(SSP['base_amount']['mfj'])}"),
        ("i1040gi-draft", gi, f"enter {money(SSP['base_amount']['other'])}"),
        ("i1040gi-draft", gi, f"Enter {money(SSP['second_amount']['mfj'])} if married filing jointly; {money(SSP['second_amount']['other'])} if single"),
        ("p915-2026", p915, f"{money(SSP['base_amount']['other'])} if you are single"),
        ("p915-2026", p915, f"{money(SSP['base_amount']['mfj'])} if you are married filing jointly"),
        ("i1040gi-draft", gi, f"by more than {money(SSP['repayment_deduction_floor']['value'])}"),
    ]:
        need(phrase in text, f"social security: '{phrase}' in {doc}")
    # Schedule 1-A (layer 7): each limit next to the words that say which line and filer it belongs to.
    S1 = P["schedule_1a"]
    f1a = " ".join(doc_pages("f1040s1a-2026"))
    th, ot, ct, st = S1["tips_overtime_threshold"], S1["overtime_max"], S1["car_threshold"], S1["senior_threshold"]
    for doc, text, phrase in [
        ("f1040s1a-2026", f1a, f"Enter the smaller of the amount on line 8 or {money(S1['tips_max']['value'])}"),
        ("f1040s1a-2026", f1a, f"Enter {money(th['other'])} ({money(th['mfj'])} if married filing jointly)"),
        ("f1040s1a-2026", f1a, f"Multiply line 13 by {money(S1['tips_overtime_reduction']['value'])}"),
        ("f1040s1a-2026", f1a, f"Enter the smaller of the amount on line 20 or {money(ot['other'])} ({money(ot['mfj'])} if married filing jointly)"),
        ("f1040s1a-2026", f1a, f"Multiply line 25 by {money(S1['tips_overtime_reduction']['value'])}"),
        ("f1040s1a-2026", f1a, f"Enter the smaller of the amount on line 29 or {money(S1['car_max']['value'])}"),
        ("f1040s1a-2026", f1a, f"Enter {money(ct['other'])} ({money(ct['mfj'])} if married filing jointly)"),
        ("f1040s1a-2026", f1a, f"Multiply line 34 by {money(S1['car_reduction']['value'])}"),
        ("f1040s1a-2026", f1a, f"Enter {money(st['other'])} ({money(st['mfj'])} if married filing jointly)"),
        ("f1040s1a-2026", f1a, f"Multiply line 39 by {S1['senior_rate']['rate']:.0%} ({S1['senior_rate']['rate']})"),
        ("f1040s1a-2026", f1a, f"Subtract line 40 from {money(S1['senior_amount']['value'])}"),
        ("f1040s1a-2026", f1a, f"Divide line 12 by {money(S1['step']['value'])}"),
        ("f1040s1a-2026", f1a, f"Divide line 33 by {money(S1['step']['value'])}"),
        ("f1040s1a-2026", f1a, "born before January 2, 1962"),
    ]:
        need(phrase in text, f"schedule 1-A: '{phrase}' in {doc}")
    # Self-employment (layer 9): rates and per-mile amounts next to the line text that uses them.
    SE, SC = P["self_employment"], P["schedule_c"]
    fse, ise = " ".join(doc_pages("f1040sse-2026")), " ".join(doc_pages("i1040sse-2026"))
    isc, p334 = " ".join(doc_pages("i1040sc-2026")), " ".join(doc_pages("p334-draft"))
    pct = lambda r: f"{r*100:g}%"
    for doc, text, phrase in [
        ("f1040sse-2026", fse, f"multiply line 3 by {pct(SE['net_earnings_rate']['rate'])} ({SE['net_earnings_rate']['rate']})"),
        ("f1040sse-2026", fse, f"If less than {money(SE['minimum_net_earnings']['value'])}, stop"),
        ("f1040sse-2026", fse, f"If {money(SE['ss_wage_base']['value'])} or more, skip lines"),
        ("f1040sse-2026", fse, f"by {pct(SE['ss_rate']['rate'])} ({SE['ss_rate']['rate']})"),
        ("f1040sse-2026", fse, f"Multiply line 6 by {pct(SE['medicare_rate']['rate'])} ({SE['medicare_rate']['rate']})"),
        ("f1040sse-2026", fse, f"Multiply line 12 by {pct(SE['deduction_rate']['rate'])} (0.50)"),
        ("i1040sse-2026", ise, f"subject to social security tax is {money(SE['ss_wage_base']['value'])}"),
        ("i1040sse-2026", ise, f"net earnings of {money(SE['minimum_net_earnings']['value'])} or more"),
        ("i1040sc-2026", isc, f"by {SC['mileage_rate']['jan_jun']*100:g} cents per mile"),
        ("i1040sc-2026", isc, f"by {SC['mileage_rate']['jul_dec']*100:g} cents per mile"),
        ("p334-draft", p334, f"rate is {SC['mileage_rate']['jan_jun']*100:g} cents per mile from January 1, 2026"),
        ("p334-draft", p334, f"and {SC['mileage_rate']['jul_dec']*100:g} cents per mile from July 1, 2026"),
        ("i1040sc-2026", isc, f"you can deduct only {pct(SC['meals_rate']['rate'])} of your business meal"),
        ("i1040sc-2026", isc, f"product samples, by {money(SC['home_office']['rate'])}"),
        ("i1040sc-2026", isc, f"cannot exceed {SC['home_office']['max_sqft']} square feet"),
        (ed("i461"), " ".join(doc_pages(ed("i461"))), f"{money(SC['excess_business_loss']['other'])} ({money(SC['excess_business_loss']['mfj'])} for taxpayers filing a joint return)"),
    ]:
        need(phrase in text, f"self-employment: '{phrase}' in {doc}")
    # Gambling and section 1256 (layer 10)
    GB, S56 = P["gambling"], P["section_1256"]
    f6781 = " ".join(doc_pages("f6781-2026"))
    for doc, text, phrase in [
        ("i1040sca-draft", " ".join(doc_pages("i1040sca-draft")), f"lesser of (1) {GB['loss_rate']['rate']*100:g}% of your gambling losses or (2) your gambling winnings"),
        ("p529", " ".join(doc_pages("p529")), f"limited to {GB['loss_rate']['rate']*100:g}% of your losses for the year"),
        ("f6781-2026", f6781, f"Multiply line 7 by {S56['short_rate']['rate']*100:g}% ({S56['short_rate']['rate']:.2f})"),
        ("f6781-2026", f6781, f"Multiply line 7 by {S56['long_rate']['rate']*100:g}% ({S56['long_rate']['rate']:.2f})"),
    ]:
        need(phrase in text, f"gambling/1256: '{phrase}' in {doc}")
else:
    exec((ROOT / "tools" / "check_params_2025.py").read_text())
exec((ROOT / "tools" / "check_params_family.py").read_text())
exec((ROOT / "tools" / "check_params_layer12.py").read_text())
exec((ROOT / "tools" / "check_params_layer13.py").read_text())
exec((ROOT / "tools" / "check_params_layer14.py").read_text())
exec((ROOT / "tools" / "check_params_layer15.py").read_text())
exec((ROOT / "tools" / "check_params_layer16.py").read_text())
exec((ROOT / "tools" / "check_params_layer17_19.py").read_text())
print(f"\n{'All amounts matched in two sources.' if not fails else f'{fails} mismatches.'}")
sys.exit(1 if fails else 0)
