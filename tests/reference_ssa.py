#!/usr/bin/env python3
"""
Independent re-implementation for the Social Security layer (check 4). Follows Pub. 915
Worksheet 1 (19 lines, with its own numbering and its line 5 exclusions set to zero), not the
Form 1040 worksheet the graph encodes: net benefits are the sum of box 5 (box 3 minus box 4 when
box 5 is blank); the base amount is $25,000, $32,000 joint, $0 for a separate filer who lived with
the spouse; the second amount is $9,000 / $12,000. Products are kept to the cent, line 6b is rounded
to whole dollars. Reads households (JSON lines) on stdin; writes expected lines.
"""
import json, sys
from decimal import Decimal as Dm, ROUND_HALF_UP
D = lambda x: Dm(str(x))
cents = lambda x: x.quantize(Dm("0.01"), rounding=ROUND_HALF_UP)
r0 = lambda x: int(D(x).quantize(Dm("1"), rounding=ROUND_HALF_UP))
for line in sys.stdin:
    h = json.loads(line)
    fs = h["filingStatus"]
    net = sum((D(s["box5"]) if "box5" in s else D(s.get("box3", 0)) - D(s.get("box4", 0))) for s in h["socialSecurity"])
    wh = sum(D(s.get("box6", s.get("box10", 0))) for s in h["socialSecurity"])
    wages = sum(D(w["box1"]) for w in h.get("w2s", []))
    pension = sum(D(r["box2a"]) for r in h.get("retirement", []))
    taxint = sum(D(i.get("box1", 0)) for i in h.get("interest", []))
    exempt = sum(D(i.get("box8", 0)) for i in h.get("interest", []))
    other = D(h.get("line8", 0)) if h["hasOther"] else Dm(0)
    adj = D(h.get("adjustments", 0)) if h["hasOther"] else Dm(0)
    apart = h.get("livedApart", False)
    together = fs == "mfs" and not apart
    w1 = max(net, Dm(0))                                   # Worksheet 1 line 1
    w2 = cents(w1 * D("0.5"))                              # line 2
    w3 = r0(wages) + r0(taxint) + r0(pension) + other      # line 3 (1040 lines 1z, 2b, 5b, 8 as rounded on the form)
    w4 = D(r0(exempt))                                     # line 4: tax-exempt interest
    w6 = w2 + w3 + w4                                      # lines 5 (exclusions, zero here) and 6
    w7 = adj                                               # line 7
    taxable = Dm(0)
    if w1 > 0 and w7 < w6:
        w8 = w6 - w7
        if together:
            w17 = cents(w8 * D("0.85"))                    # note: skip to line 17
        else:
            w9 = D(32000) if fs == "mfj" else D(25000)
            w10 = max(w8 - w9, Dm(0))
            w11 = D(12000) if fs == "mfj" else D(9000)
            w12 = max(w10 - w11, Dm(0))
            w13 = min(w10, w11)
            w14 = cents(w13 * D("0.5"))
            w15 = min(w2, w14)
            w16 = cents(w12 * D("0.85"))
            w17 = w15 + w16
        w18 = cents(w1 * D("0.85"))
        taxable = min(w17, w18)
    l6b = r0(taxable)
    l9 = r0(wages) + r0(taxint) + r0(pension) + l6b + other
    if h["hasOther"] and w1 <= 0:
        l9 = None                                          # line 8 is only asked when there are benefits
    num = lambda x: None if x is None else float(x) if x != int(x) else int(x)
    print(json.dumps({"id": h["id"], "l6a": r0(w1), "l6b": l6b, "l6d": fs == "mfs" and apart and w1 > 0, "l9": num(l9),
                      "agi": num(r0(wages) + r0(taxint) + r0(pension) + l6b + other - adj), "l25b": r0(wh)}))
