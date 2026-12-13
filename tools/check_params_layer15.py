# Layer 15 (education credits, Form 8863; student loan interest) param checks, run by check_params.py for both years.
# Amounts of 100 or more must be printed in every listed source; rates as "NN%"; small counts by a phrase.
_t15 = {}
def _txt15(d):
    if d not in _t15:
        _t15[d] = " ".join(doc_pages(d))
    return _t15[d]
SMALL = {"under24_age": ["under age 24", "under 24"], "prior_aotc_years_max": ["for more than 4 tax years", "4 tax years", "any 4 prior tax years"],
         "prepaid_months_next_year": ["first 3 months", "January–March", "January-March", "January through March"]}
for group in ("education", "student_loan_interest"):
    for key, item in P[group].items():
        for field, x in item.items():
            if field == "sources":
                continue
            for d in item["sources"]:
                t = _txt15(d)
                if isinstance(x, float) and x < 1:
                    ok = any(p in t for p in (f"{x*100:g}%", f"{x*100:g} %"))
                elif x < 100:
                    ok = any(p in t for p in SMALL[key])
                else:
                    ok = f"{x:,}" in t
                need(ok, f"layer 15: {group}.{key}.{field}={x} in {d}")
E = P["education"]; S = P["student_loan_interest"]
need(E["aotc_full_rate_part"]["value"] + E["aotc_second_rate"]["rate"] * (E["aotc_expense_cap"]["value"] - E["aotc_full_rate_part"]["value"]) == E["aotc_max_per_student"]["value"], "layer 15: AOTC maximum = 2,000 + 25% of the next 2,000")
need(E["llc_rate"]["rate"] * E["llc_expense_cap"]["value"] == E["llc_max_per_return"]["value"], "layer 15: LLC maximum = 20% of 10,000")
for s in ("mfj", "other"):
    need(E["magi_limit"][s] - E["magi_range"][s] == E["magi_phaseout_start"][s], f"layer 15: Form 8863 phase-out start + range = limit ({s})")
    need(S["phaseout_end"][s] - S["phaseout_start"][s] == S["phaseout_range"][s], f"layer 15: student loan phase-out end - start = range ({s})")
