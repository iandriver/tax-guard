#!/usr/bin/env python3
"""
Independent re-implementation for the Form 8606 layer (check 4). Written from the Form 8606 Part I
and II line text, not from the graph: one form per person; line 7 = traditional IRA payouts less
rollovers, QCDs and conversions; line 8 = conversions; line 9 = line 6 + 7 + 8; line 10 = line 5 /
line 9 as a decimal (kept to five places here, the form asks for at least three), capped at 1.000;
lines 11 and 12 to the cent; line 14 = line 3 - line 13 (not below 0); line 15c = line 7 - line 12; line 18 =
line 8 - line 11. Form 1040 line 4a is box 1 of every traditional IRA payout, line 4b is 15c + 18
for both people, rounded to whole dollars. Reads households (JSON lines) on stdin.
Part III (layer 16): line 19 = Roth payouts (code J, or T without five years) less rollovers; line 23 = 19 - 22; line 24 =
earlier conversion basis + this year's conversion; line 25c = 23 - 24 to line 4b; Form 5329 line 1 (code J only) = 25c plus
the recapture amount, found by walking the payout over the conversion layers (function recapture).
"""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP, ROUND_HALF_EVEN
D = lambda x: Dm(str(x))
cents = lambda x: x.quantize(Dm("0.01"), rounding=ROUND_HALF_EVEN)
r0 = lambda x: int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
ROTH = lambda r: r.get("codes") in ("J", "T")


def recapture(dist, older, window):
    """Pub. 590-B / Form 5329 ordering, written as a walk over layers: contributions are already taken out of `dist`;
    then conversions before the window as one block; then each window year oldest first, its taxed part before its
    untaxed part. Returns the amount that landed on taxed parts inside the window."""
    layers = [(older, False)] + [x for t, n in window for x in ((t, True), (n, False))]
    left, rec = dist, Dm(0)
    for amt, taxed in layers:
        take = min(left, amt)
        if taxed:
            rec += take
        left -= take
    return rec


for line in sys.stdin:
    h = json.loads(line)
    out = {"id": h["id"]}
    l4a = l4b = l5b = tenpct = Dm(0)
    for who in ("you", "spouse"):
        mine = [r for r in h["retirement"] if r.get("ira") and not ROTH(r) and bool(r.get("isSpouse8606", False)) == (who == "spouse")]
        roths = [r for r in h["retirement"] if ROTH(r) and bool(r.get("isSpouse8606", False)) == (who == "spouse")]
        f = h["form8606"].get(who, {})
        l1, l2, l4, l6 = (D(f.get(k, 0)) for k in ("nondeductibleContributions", "priorBasis", "contributionsMadeNextYear", "yearEndValue"))
        l3 = l1 + l2; l5 = l3 - l4
        l7 = sum((max(D(r["box1"]) - D(r.get("rolledOver", 0)) - D(r.get("qcd", 0)) - D(r.get("convertedToRoth", 0)), Dm(0)) for r in mine), Dm(0))
        l8 = sum((D(r.get("convertedToRoth", 0)) for r in mine), Dm(0))
        l9 = l6 + l7 + l8
        ratio = Dm(1) if l9 <= 0 else min(Dm(1), (l5 / l9).quantize(Dm("0.00001"), rounding=ROUND_HALF_EVEN))
        l11 = cents(l8 * ratio); l12 = cents(l7 * ratio)
        l14 = max(l3 - l11 - l12, Dm(0)); l15c = l7 - l12; l18 = l8 - l11   # basis never below 0
        if not mine: l14 = l15c = l18 = Dm(0)
        W = who.capitalize()
        out[f"l14{W}"] = float(l14); out[f"l15c{W}"] = float(l15c); out[f"l18{W}"] = float(l18)
        l4a += sum((D(r["box1"]) for r in mine), Dm(0)); l4b += l15c + l18
        # Part III (Roth payouts) and Form 5329 line 1
        l19 = sum((max(D(r["box1"]) - D(r.get("rolledOver", 0)), Dm(0)) for r in roths), Dm(0))
        l22, l24p = D(f.get("rothContributionBasis", 0)), D(f.get("rothConversionBasisPrior", 0))
        l11 = l8 - l18 if mine else Dm(0)
        l24 = l24p + (l8 if mine else Dm(0))
        l23 = max(l19 - l22, Dm(0)); l25c = max(l23 - l24, Dm(0))
        window = [(D(c.get("taxable", 0)), D(c.get("nontaxable", 0))) for _, c in sorted(f.get("recentConversions", {}).items())]
        window += [(l18 if mine else Dm(0), l11)]
        older = l24 - sum((t + n for t, n in window), Dm(0))
        early = any(r["codes"] == "J" for r in roths)
        f5329 = l25c + recapture(min(l23, l24), older, window) if early else Dm(0)
        out[f"l25c{W}"] = float(l25c); out[f"f5329{W}"] = float(f5329)
        l4a += sum((D(r["box1"]) for r in roths), Dm(0)); l4b += l25c; tenpct += f5329
    for r in h["retirement"]:
        if not r.get("ira"): l5b += D(r["box2a"])
    # the engine rounds a Dollar times a rate to cents first, then to whole dollars
    out.update(l4a=r0(l4a), l4b=r0(l4b), agi=r0(l4b) + r0(l5b), s2l5=r0(cents(tenpct * Dm("0.10"))))
    print(json.dumps(out))
