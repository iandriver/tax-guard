# Layers 17-19 (Form 8801, Form 5329, Schedule E / Form 8582) param checks, run by check_params.py for both years.
# Every dollar amount must be printed in every listed source; rates as "NN%" (with ctx: printed as "NN% (0.NN) <ctx>" in the
# sources that have that line); day counts next to the word "days".
_t17 = {}
def _txt17(d):
    if d not in _t17:
        _t17[d] = " ".join(doc_pages(d))
    return _t17[d]
for grp in ("amt_credit", "form5329", "rental"):
    for key, item in P[grp].items():
        for field, x in item.items():
            if field in ("sources", "ctx") or x == 0:
                continue
            for d in item["sources"]:
                t = _txt17(d)
                if field == "rate" and item.get("ctx") and item["ctx"] in t:   # the form line the rate belongs to
                    shown = f"{x*100:g}% ({x:.2f}) {item['ctx']}"
                    ok = shown in t
                elif field == "rate":
                    ok = f"{x*100:g}%" in t
                    shown = f"{x*100:g}%"
                elif key.endswith("_days"):
                    ok = f"{x} days" in t
                    shown = f"{x} days"
                elif field == "age50":   # the notice prints the catch-up amount instead of the total
                    ok = f"${x:,}" in t or f"${x - item['value']:,}" in t
                    shown = f"${x:,} (or the ${x - item['value']:,} catch-up)"
                else:
                    ok = f"${x:,}" in t
                    shown = f"${x:,}"
                need(ok, f"layers 17-19: {grp}.{key}.{field}={shown} in {d}")
# The Form 8801 amounts are LAST year's AMT amounts: they must match last year's params file (amt) where it has them.
_prior = yaml.safe_load((ROOT / "params" / f"ty{int(YEAR) - 1}.yaml").read_text()) if (ROOT / "params" / f"ty{int(YEAR) - 1}.yaml").exists() else None
if _prior and "amt" in _prior:
    for k8, ka in (("exemption", "exemption"), ("phaseout_start", "phaseout_start")):
        for st in ("single", "mfj", "mfs"):
            if st in P["amt_credit"][k8] and st in _prior["amt"].get(ka, {}):
                need(P["amt_credit"][k8][st] == _prior["amt"][ka][st], f"layer 17: amt_credit.{k8}.{st} = last year's amt.{ka}.{st}")
