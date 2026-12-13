# Layer 14 (NIIT Form 8960, AMT Form 6251) param checks, run by check_params.py for both years.
# Each dollar amount must be printed in every listed source; each rate as "NN% (0.NN)" or "N.N%".
_txt = {}
def _t(d):
    if d not in _txt:
        _txt[d] = " ".join(doc_pages(d))
    return _txt[d]
for group in ("niit_form", "amt"):
    for key, item in P[group].items():
        for field, x in item.items():
            if field == "sources":
                continue
            for d in item["sources"]:
                t = _t(d)
                if isinstance(x, float) and x < 1:
                    pats = [f"{x*100:g}%", f"{x*100:.1f}%", f"({x:.2f})"]
                    ok = any(p in t for p in pats)
                else:
                    ok = f"{x:,}" in t
                need(ok, f"layer 14: {group}.{key}.{field}={x} in {d}")
A = P["amt"]
# Internal consistency: subtraction = (high - low) x breakpoint; complete = start + exemption / rate.
need(round((A["rates"]["high"] - A["rates"]["low"]) * A["rate_breakpoint"]["value"]) == A["rate_subtraction"]["value"], "layer 14: 2% x breakpoint = subtraction")
need(round((A["rates"]["high"] - A["rates"]["low"]) * A["rate_breakpoint"]["mfs"]) == A["rate_subtraction"]["mfs"], "layer 14: 2% x MFS breakpoint = MFS subtraction")
for s in ("single", "mfj", "mfs"):
    need(A["phaseout_start"][s] + A["exemption"][s] / A["phaseout_rate"]["rate"] == A["phaseout_complete"][s], f"layer 14: {s} exemption gone at start + exemption / rate")
need(A["mfs_line4_start"]["value"] == A["phaseout_complete"]["mfs"], "layer 14: MFS line 4 addition starts where the MFS exemption is gone")
need(A["mfs_line4_addition"]["full_at"] == A["mfs_line4_start"]["value"] + A["mfs_line4_addition"]["max"] / A["mfs_line4_addition"]["rate"], "layer 14: MFS addition full at start + max / rate")
cg = P["capital_gains"]
for s in ("single", "mfj", "mfs", "hoh"):
    need(A["part3_zero_rate_max"][s] == cg["zero_rate_max"][s] and A["part3_fifteen_rate_max"][s] == cg["fifteen_rate_max"][s], f"layer 14: Form 6251 Part III {s} breakpoints = QDCGT breakpoints")
