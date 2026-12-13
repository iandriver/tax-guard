# Phrase checks for params/ty2025.yaml, run by check_params.py 2025 (same names in scope).
# Each amount must sit next to the words that say which line and filer it belongs to.
SSP = P["social_security"]
gi, p915 = " ".join(doc_pages("i1040gi-2025")), " ".join(doc_pages("p915-2025"))
S1 = P["schedule_1a"]
f1a = " ".join(doc_pages("f1040s1a-2025"))
th, ot, ct, st = S1["tips_overtime_threshold"], S1["overtime_max"], S1["car_threshold"], S1["senior_threshold"]
SE, SC = P["self_employment"], P["schedule_c"]
fse, ise = " ".join(doc_pages("f1040sse-2025")), " ".join(doc_pages("i1040sse-2025"))
isc, p334 = " ".join(doc_pages("i1040sc-2025")), " ".join(doc_pages("p334-2025"))
sca = " ".join(doc_pages("i1040sca-2025"))
pct = lambda r: f"{r*100:g}%"
for doc, text, phrase in [
    ("i1040gi-2025", gi, f"Married filing jointly, enter {money(SSP['base_amount']['mfj'])}"),
    ("i1040gi-2025", gi, f"enter {money(SSP['base_amount']['other'])}"),
    ("i1040gi-2025", gi, f"Enter {money(SSP['second_amount']['mfj'])} if married filing jointly; {money(SSP['second_amount']['other'])} if single"),
    ("p915-2025", p915, f"{money(SSP['base_amount']['other'])} if you are single"),
    ("p915-2025", p915, f"{money(SSP['base_amount']['mfj'])} if you are married filing jointly"),
    ("f1040s1a-2025", f1a, f"Enter the smaller of the amount on line 6 or {money(S1['tips_max']['value'])}"),
    ("f1040s1a-2025", f1a, f"Enter {money(th['other'])} ({money(th['mfj'])} if married filing jointly)"),
    ("f1040s1a-2025", f1a, f"Enter the smaller of the amount on line 14c or {money(ot['other'])} ({money(ot['mfj'])} if married filing jointly)"),
    ("f1040s1a-2025", f1a, f"Enter the smaller of the amount on line 23 or {money(S1['car_max']['value'])}"),
    ("f1040s1a-2025", f1a, f"Enter {money(ct['other'])} ({money(ct['mfj'])} if married filing jointly)"),
    ("f1040s1a-2025", f1a, f"Enter {money(st['other'])} ({money(st['mfj'])} if married filing jointly)"),
    ("f1040s1a-2025", f1a, f"Subtract line 34 from {money(S1['senior_amount']['value'])}"),
    ("f1040s1a-2025", f1a, "born before January 2, 1961"),
    ("i1040sca-2025", sca, "Enter $40,000"),
    ("i1040sca-2025", sca, "Enter $500,000 ($250,000 if married filing separately)"),
    ("f1040sse-2025", fse, f"multiply line 3 by {pct(SE['net_earnings_rate']['rate'])} ({SE['net_earnings_rate']['rate']})"),
    ("f1040sse-2025", fse, f"If less than {money(SE['minimum_net_earnings']['value'])}, stop"),
    ("f1040sse-2025", fse, f"If {money(SE['ss_wage_base']['value'])} or more, skip lines"),
    ("i1040sse-2025", ise, f"subject to social security tax is {money(SE['ss_wage_base']['value'])}"),
    ("i1040sc-2025", isc, f"for business use is {SC['mileage_rate']['jan_jun']*100:g} cents per"),
    ("p334-2025", p334, f"creased to {SC['mileage_rate']['jan_jun']*100:g} cents a mile"),
    ("i1040sc-2025", isc, f"you can deduct only {pct(SC['meals_rate']['rate'])} of your business meal"),
    ("i1040sc-2025", isc, f"cannot exceed {SC['home_office']['max_sqft']} square feet"),
    ("i461-2025", " ".join(doc_pages("i461-2025")), f"{money(SC['excess_business_loss']['other'])} ({money(SC['excess_business_loss']['mfj'])} for taxpayers filing a joint return)"),
]:
    need(phrase in text, f"2025: '{phrase}' in {doc}")
# Gambling and section 1256 (layer 10): 2025 has no 90% limit, losses only up to winnings
GB, S56 = P["gambling"], P["section_1256"]
need(GB["loss_rate"]["rate"] == 1, "2025 gambling loss_rate must be 1 (no 90% limit before 2026)")
f6781_25 = " ".join(doc_pages("f6781-2025"))
for doc, text, phrase in [
    ("i1040sca-2025", " ".join(doc_pages("i1040sca-2025")), "but only to the extent of gambling winnings reported on Schedule 1 (Form 1040), line 8b"),
    ("p525-2025", " ".join(doc_pages("p525-2025")), "you can deduct gambling losses you had during the year, but only up to the amount of your winnings"),
    ("f6781-2025", f6781_25, f"Multiply line 7 by {S56['short_rate']['rate']*100:g}% ({S56['short_rate']['rate']:.2f})"),
    ("f6781-2025", f6781_25, f"Multiply line 7 by {S56['long_rate']['rate']*100:g}% ({S56['long_rate']['rate']:.2f})"),
]:
    need(phrase in text, f"2025 gambling/1256: '{phrase}' in {doc}")
