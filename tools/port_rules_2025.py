#!/usr/bin/env python3
"""Port the 2026 rule records to tax year 2025 (rules/ty2025/*.yaml).

For each rule and each of its sources it picks the 2025 edition of the same document (X-draft or
X-2026 -> X-2025, Rev. Proc. 2025-32 -> 2024-40; documents with no yearly edition stay as they are),
then looks for the quote there: first as written, then with the years moved back one, then with
2026 dollar amounts swapped for their 2025 values (from params/ty2026.yaml and ty2025.yaml).
The statement gets the same year and amount swap. Nothing is accepted on trust: the output keeps
`port: auto` on every rule, and a rule whose quote wasn't found gets `port: needs_review` and the
2026 quote, so check_quotes.py --year 2025 fails until a person fixes it.

  python3 tools/port_rules_2025.py          # write rules/ty2025/, print a report
  python3 tools/port_rules_2025.py --keep   # don't overwrite rule files already in rules/ty2025/
"""
import json, re, sys
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_quotes import find, SRC, ROOT

man = json.loads((SRC / "manifest.json").read_text())
from year2025 import AMOUNTS, back_a_year, swap_amounts, to2025
# Hand fixes, by rule id (a rule with new_in: <file> is a 2025-only rule added to that file; absent: true leaves a 2026-only rule out): statement (used as written), kind, fix {source index: {doc, quote}}, drop [index], add [{doc, quote}]
OVR = yaml.safe_load((ROOT / "rules/ty2025/overrides.yml").read_text()) or {}


def doc2025(doc):
    for cand in (re.sub(r"-(draft|2026)$", "-2025", doc), doc + "-2025", {"rp-25-32": "rp-24-40"}.get(doc)):
        if cand and cand in man:
            return cand
    return doc


def main():
    keep = "--keep" in sys.argv
    out_dir = ROOT / "rules/ty2025"; out_dir.mkdir(exist_ok=True)
    tally = {"as written": 0, "years moved": 0, "amounts swapped": 0, "not found": 0}
    review = []
    for rf in sorted((ROOT / "rules").glob("*.yaml")):
        target = out_dir / rf.name
        if keep and target.exists():
            continue
        rules = yaml.safe_load(rf.read_text())
        ported = []
        for r in rules:
            if (OVR.get(r["id"]) or {}).get("absent"):   # a 2026-only rule (absent: true)
                continue
            nr = {k: v for k, v in r.items() if k != "sources"}
            nr["statement"] = to2025(r["statement"])
            nr["sources"], ok = [], True
            for s in r["sources"]:
                d = doc2025(s["doc"])
                pdf = SRC / man[d]["versions"][-1]["file"]
                for how, q in [("as written", s["quote"]), ("years moved", back_a_year(s["quote"])),
                               ("amounts swapped", swap_amounts(back_a_year(s["quote"])))]:
                    if find(pdf, q):
                        tally[how] += 1; nr["sources"].append({"doc": d, "quote": q}); break
                else:
                    tally["not found"] += 1; ok = False
                    nr["sources"].append({"doc": d, "quote": s["quote"]})
                    review.append(f"{r['id']}: {d}: {s['quote'][:80]}")
            o = OVR.get(r["id"])
            if o:
                for i, f in (o.get("fix") or {}).items():
                    nr["sources"][int(i)] = {"doc": f.get("doc", nr["sources"][int(i)]["doc"]), "quote": f["quote"]}
                nr["sources"] = [x for i, x in enumerate(nr["sources"]) if i not in (o.get("drop") or [])] + (o.get("add") or [])
                for k in ("statement", "kind"):
                    if k in o:
                        nr[k] = o[k]
                ok = all(find(SRC / man[x["doc"]]["versions"][-1]["file"], x["quote"]) for x in nr["sources"])
                if not ok:
                    review.append(f"{r['id']}: override quote not found")
            nr["port"] = ("manual" if o else "auto") if ok else "needs_review"
            ported.append(nr)
        for rid, o in OVR.items():  # rules that exist only in 2025 (new_in: the file they join)
            if o.get("new_in") == rf.name:
                nr = {"id": rid, **{k: v for k, v in o.items() if k != "new_in"}}
                ok = all(find(SRC / man[x["doc"]]["versions"][-1]["file"], x["quote"]) for x in nr["sources"])
                if not ok:
                    review.append(f"{rid}: new 2025 rule quote not found")
                nr["port"] = "manual" if ok else "needs_review"
                ported.append(nr)
        header = f"# Tax year 2025 port of rules/{rf.name} (tools/port_rules_2025.py). Quotes checked against final 2025 documents.\n"
        target.write_text(header + "\n" + yaml.safe_dump(ported, sort_keys=False, allow_unicode=True, width=100))
    print(json.dumps(tally))
    print(f"{len(AMOUNTS)} amount swaps: " + ", ".join(f"{k}->{v}" for k, v in sorted(AMOUNTS.items())))
    print("\nNeeds review:\n" + "\n".join(review))


if __name__ == "__main__":
    main()
