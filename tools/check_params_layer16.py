# Layer 16 (Form 2210 underpayment penalty, Form 1040-ES) param checks, run by check_params.py for both years.
# Amounts must be printed in every listed source; rates as "NN%" (or the rate ruling's "N percent ... quarter beginning"
# sentence); due dates in the form's own spelling.
from datetime import date as _d
_t16 = {}
def _txt16(d):
    if d not in _t16:
        _t16[d] = " ".join(doc_pages(d))
    return _t16[d]
ET = P["estimated_tax"]
for key in ("min_owed", "high_income_agi"):
    for field, x in ET[key].items():
        if field == "sources":
            continue
        for d in ET[key]["sources"]:
            need(f"${x:,}" in _txt16(d), f"layer 16: estimated_tax.{key}.{field}=${x:,} in {d}")
# the higher prior-year percentage: "substitute 110% for 100%" (a bare "110%" or "100%" is printed all over these documents)
_hi = ET["high_income_rate"]["rate"] * 100
need(any(f"substitute {_hi:g}% for 100%" in _txt16(d) for d in ET["high_income_rate"]["sources"]) and _hi != 100,
     f"layer 16: estimated_tax.high_income_rate={_hi:g}% as 'substitute {_hi:g}% for 100%' in a source")
for key in ("current_year_rate", "high_income_rate", "installment_share"):
    x = ET[key]["rate"]
    for d in ET[key]["sources"]:
        need(f"{x*100:g}%" in _txt16(d), f"layer 16: estimated_tax.{key}={x*100:g}% in {d}")
MON = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
for key in ("due_dates", "next_year_due_dates"):
    for s in ET[key]["dates"]:
        dt = _d.fromisoformat(s)
        forms = [f"{dt.month}/{dt.day}/{dt.year % 100:02d}", f"{dt.month:02d}/{dt.day:02d}/{dt.year % 100:02d}", f"{MON[dt.month-1]} {dt.day}, {dt.year}",
                 f"{['January','February','March','April','May','June','July','August','September','October','November','December'][dt.month-1]} {dt.day}, {dt.year}"]
        for d in ET[key]["sources"]:
            need(any(f in _txt16(d) for f in forms), f"layer 16: {key} {s} in {d}")
        if not ET[key]["sources"]:
            need(dt.weekday() < 5, f"layer 16: {key} {s} (no IRS source yet) falls on a weekday")
for rp in ET["rate_periods"]:
    t = _txt16(rp["source"])
    if rp["source"].startswith(("irb", "rr-")):
        phrase = f"an underpayment rate of {rp['rate']*100:g} percent are established for the calendar quarter beginning {rp['quarter']}"
    else:
        phrase = f"Rate Period"
        need(f"{rp['quarter'].replace('-', '-')}" in t.replace("–", "-"), f"layer 16: rate period '{rp['quarter']}' printed in {rp['source']}")
        phrase = f"x {rp['rate']:.2f}" if f"x {rp['rate']:.2f}" in t else f"× {rp['rate']:.2f}"
    need(phrase in t, f"layer 16: rate {rp['rate']*100:g}% for {rp['start']}-{rp['end']} in {rp['source']}")
# the periods must tile the year from the day after the first due date to the return due date
need(ET["rate_periods"][0]["start"] == str(_d.fromisoformat(ET["due_dates"]["dates"][0]).replace(day=16)), "layer 16: first rate period starts the day after April 15")
need(ET["rate_periods"][-1]["end"] == ET["return_due"]["date"], "layer 16: last rate period ends on the return due date")
for a, b in zip(ET["rate_periods"], ET["rate_periods"][1:]):
    need((_d.fromisoformat(b["start"]) - _d.fromisoformat(a["end"])).days == 1, f"layer 16: rate periods {a['end']} -> {b['start']} touch")
