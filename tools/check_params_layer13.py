# Layer 13 (QBI, Form 8995) param checks, run by check_params.py for both years (same names in scope).
QB = P["qbi"]; T = QB["threshold"]
f8995, i8995 = " ".join(doc_pages(f"f8995-{SUF}")), " ".join(doc_pages(f"i8995-{SUF}"))
rp = " ".join(doc_pages("rp-25-32" if YEAR == "2026" else "rp-24-40"))
if YEAR == "2026":
    phrases = [(f"f8995-{SUF}", f8995, f"at or below {money(T['other'])} ({money(T['mfs'])} if married filing separately; {money(T['mfj'])} if married filing jointly)"),
               (f"i8995-{SUF}", i8995, f"less than or equal to {money(T['mfj'])} if married filing jointly, {money(T['mfs'])} if married filing separately, and {money(T['other'])} for all other returns"),
               (f"i8995-{SUF}", i8995, f"Enter {money(QB['minimum_deduction']['value'])} if your active qualified business income is at least {money(QB['minimum_deduction']['active_qbi_floor'])}"),
               ("rp-25-32", rp, money(T['mfs'])), ("rp-25-32", rp, money(T['mfj'])), ("rp-25-32", rp, money(QB['minimum_deduction']['value']))]
else:
    phrases = [(f"f8995-{SUF}", f8995, f"at or below {money(T['other'])} ({money(T['mfj'])} if married filing jointly)"),
               (f"i8995-{SUF}", i8995, f"less than or equal to {money(T['mfj'])} if married filing jointly, and {money(T['other'])} for all other returns"),
               ("rp-24-40", rp, money(T['other'])), ("rp-24-40", rp, money(T['mfj']))]
phrases.append((f"f8995-{SUF}", f8995, f"Multiply line 4 by {QB['component_rate']['rate']*100:g}% ({QB['component_rate']['rate']:.2f})"))
for doc, text, phrase in phrases:
    need(phrase in text, f"layer 13: '{phrase}' in {doc}")
