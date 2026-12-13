# Layer 12 (1099-K, 1099-MISC, HSAs) param checks, run by check_params.py for both years (same names in scope).
HS, KT = P["hsa"], P["form1099k"]
f8889, i8889 = " ".join(doc_pages(f"f8889-{SUF}")), " ".join(doc_pages(f"i8889-{SUF}"))
p969 = " ".join(doc_pages(f"p969-{SUF}"))
gi12 = " ".join(doc_pages(f"i1040gi-{SUF}"))
s, f_, c = HS["limit"]["self_only"], HS["limit"]["family"], HS["catch_up"]["value"]
for doc, text, phrase in [
    (f"f8889-{SUF}", f8889, f"enter {money(s)} ({money(f_)} for family coverage)"),
    (f"f8889-{SUF}", f8889, f"If you were under age {HS['catch_up']['age']} at the end of {YEAR}"),
    (f"f8889-{SUF}", f8889, f"Enter 20% ({HS['additional_tax_rate']['rate']:.2f}) of the distributions included on line 16"),
    (f"i8889-{SUF}", i8889, f"enter {money(s)} for a self-only HDHP or {money(f_)} for a family HDHP on line 3"),
    (f"i8889-{SUF}", i8889, f"Enter {money(s)} on the line below for the month. If you were age 55 or older at the end of {YEAR}, enter {money(s + c)} for the month."),
    (f"i8889-{SUF}", i8889, f"Enter {money(f_)} on the line below for the month. If, at the end of {YEAR}, you were unmarried and age 55 or older, enter {money(f_ + c)} for the month."),
    (f"i8889-{SUF}", i8889, f"you can make an additional contribution of {money(c)}"),
    (f"i8889-{SUF}", i8889, f"enter {money(c)} on line 7"),
    (f"p969-{SUF}", p969, f"if you have self-only HDHP coverage, you can contribute up to {money(s)}"),
    (f"p969-{SUF}", p969, f"If you have family HDHP coverage, you can contribute up to {money(f_)}"),
    (f"p969-{SUF}", p969, f"plus the additional contribution of {money(c)}"),
    (f"i1040gi-{SUF}", gi12, f"more than {money(KT['threshold']['amount'])} and the total number of your transactions is more than {KT['threshold']['transactions']}"),
]:
    need(phrase in text, f"layer 12: '{phrase}' in {doc}")
