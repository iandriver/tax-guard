#!/usr/bin/env python3
"""Independent wash sale reference: tracks every share on its own (no lot splitting), straight from Pub. 550:
61-day window, any account or spouse, IRA replacements lose the loss, match earliest purchase first, each bought
share replaces one sold share, basis and holding period move to the replacement share. Reads JSON lines
{id, trades:[...]} (integer shares, every taxable sell names its lot) and prints {id, sells:{trade: {disallowed,
basis, start}}, held:{buy: basis of its still-held shares that carry a wash sale adjustment}}."""
import json, sys
from datetime import date
from fractions import Fraction as F

def d(s): return date.fromisoformat(s).toordinal()

for line in sys.stdin:
    case = json.loads(line)
    T = case["trades"]
    units = []   # one per share
    for i, t in enumerate(T):
        if t["action"] == "buy":
            per = F(str(t["amount"])) / t["shares"]
            for k in range(t["shares"]):
                units.append({"buy": t["id"], "seq": i, "date": d(t["date"]), "start": d(t["date"]), "basis": per, "key": t["symbol"],
                              "acct": (t.get("owner", "you"), t.get("account")), "type": t.get("accountType", "taxable"), "sold": False, "used": False})
    out = {}
    sells = sorted([t for t in T if t["action"] == "sell"], key=lambda t: (d(t["date"]), T.index(t)))
    for s in sells:
        mine = [u for u in units if u["buy"] == s["lot"] and not u["sold"]][: s["shares"]]
        for u in mine: u["sold"] = True; u["used"] = True
        if s.get("accountType", "taxable") != "taxable":
            continue
        per = F(str(s["amount"])) / s["shares"]
        dis = F(0); basis = F(0)
        sd = d(s["date"])
        cands = sorted([u for u in units if u["key"] == s["symbol"] and abs(u["date"] - sd) <= 30 and not u["used"] and not u["sold"]
                        and u["type"] != "other_retirement"], key=lambda u: u["seq"])
        ci = 0
        for u in mine:   # each sold share is its own loss; matched to the next unused replacement share
            basis += u["basis"]
            loss = u["basis"] - per
            if loss <= 0 or ci >= len(cands): continue
            r = cands[ci]; ci += 1; r["used"] = True
            dis += loss
            if r["type"] == "taxable":
                r["basis"] += loss; r["adj"] = True; r["start"] = min(r["start"], r["date"] - (sd - u["start"]))
        out[s["id"]] = {"disallowed": float(dis), "basis": float(basis), "start": min(u["start"] for u in mine)}
    held = {}
    for u in units:
        if not u["sold"] and u.get("adj"): held[u["buy"]] = held.get(u["buy"], 0) + u["basis"]
    print(json.dumps({"id": case["id"], "sells": out, "held": {k: float(v) for k, v in held.items()}}))
