#!/usr/bin/env python3
"""
What changed at the IRS, and which of our rules does it touch?

Run after fetch_irs_sources.py. Two modes:

  python3 tools/irs_changes.py revisions
      For every document the IRS has re-issued since we pinned it (a draft revised,
      a draft replaced by the final), compare the last two pinned versions and list
      the rules that cite that document. A rule is marked TOUCHED when its quote is
      gone from the new version or holds an amount that changed.

  python3 tools/irs_changes.py year 2025 2026
      Compare every document pinned for both years (name-2025 against name-2026, or
      name-draft when the final isn't out). Writes build/year_changes_2025_2026.json
      with every change and its trust tier, and a candidate year map in the same
      format as graph/ty2025/year_map.json ("new amount": "old amount", line maps),
      for a person to check before porting rules to the new year.

Trust tiers (backtested on 2025 -> 2026, see tools/backtest_year_diff.py):
  confirmed  two or more documents show the same change
  likely     one document, new amount 0-10% higher (inflation adjustment)
  review     anything else: law changes, rewritten examples, and mis-pairings
Exit code 1 when a rule is touched, so it can gate a scheduled run.
"""
import json, re, sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import year_diff  # noqa: E402
from check_quotes import find, norm  # noqa: E402

SRC = ROOT / "irs_sources"
# The yearly inflation revenue procedure, by the tax year it covers. Add next year's when out.
REV_PROCS = {"2025": "rp-24-40", "2026": "rp-25-32"}
FORM_KEYS = {"f1040": "form1040", "f1040s1": "schedule1", "f1040s1a": "schedule1A", "f1040s2": "schedule2",
             "f1040s3": "schedule3", "f1040sa": "scheduleA", "f1040sb": "scheduleB", "f1040sd": "scheduleD",
             "f1040sse": "scheduleSE", "f8959": "form8959", "f8960": "form8960", "f8995": "form8995",
             "f6251": "form6251", "f8606": "form8606", "f8949": "form8949", "f2441": "form2441",
             "f8863": "form8863", "f8889": "form8889", "f1040s8812": "schedule8812", "f5329": "form5329"}


def rules_citing(rule_dirs):
    out = {}
    for d in rule_dirs:
        for rf in sorted(d.glob("*.yaml")):
            for r in yaml.safe_load(rf.read_text()) or []:
                for s in r.get("sources", []):
                    out.setdefault(s["doc"], []).append((r["id"], s["quote"], rf.relative_to(ROOT)))
    return out


def money_str(v):
    v = float(v)
    return f"${v:,.0f}" if v == int(v) else f"${v:,.2f}"


def revisions():
    manifest = json.loads((SRC / "manifest.json").read_text())
    cites = rules_citing([ROOT / "rules", ROOT / "rules" / "ty2025"])
    touched = 0
    for name, e in sorted(manifest.items()):
        vs = e["versions"]
        if len(vs) < 2:
            continue
        old, new = SRC / vs[-2]["file"], SRC / vs[-1]["file"]
        r = year_diff.diff(old, new)
        print(f"\n== {name}: {vs[-2]['file']} -> {vs[-1]['file']}")
        for x in r["amounts"]:
            print(f"   amount  {money_str(x['old'])} -> {money_str(x['new'])}  {x['text'][:80]}")
        for n, o in r.get("renumbered", {}).items():
            print(f"   line    {o} is now {n}")
        for x in r.get("added", []):
            print(f"   added   {x['line']}: {x['text'][:80]}")
        for x in r.get("removed", []):
            print(f"   removed {x['line']}: {x['text'][:80]}")
        changed_amounts = {x["old"] for x in r["amounts"]}
        for rid, quote, rf in cites.get(name, []):
            gone = find(new, quote) is None
            amt = [a for a in year_diff.money(quote) if str(a) in changed_amounts]
            flag = "TOUCHED" if gone or amt else "ok     "
            why = "quote no longer in the document" if gone else (f"quote holds changed amount {amt[0]}" if amt else "")
            print(f"   {flag} rule {rid} ({rf}) {why}")
            touched += flag == "TOUCHED"
    print(f"\n{touched} rule(s) touched.")
    return 1 if touched else 0


def year(old_tag, new_tag):
    manifest = json.loads((SRC / "manifest.json").read_text())
    names = set(manifest)
    latest = lambda n: SRC / manifest[n]["versions"][-1]["file"]
    found, lines, per_doc = {}, {}, {}
    pairs = []
    for n in sorted(names):
        if not n.endswith("-" + old_tag):
            continue
        base = n[: -len(old_tag) - 1]
        new = next((c for c in (f"{base}-{new_tag}", f"{base}-draft") if c in names), None)
        if new:
            pairs.append((base, n, new))
    if REV_PROCS.get(old_tag) in names and REV_PROCS.get(new_tag) in names:
        pairs.append(("rev-proc", REV_PROCS[old_tag], REV_PROCS[new_tag]))
    for base, n, new in pairs:
        r = year_diff.diff(latest(n), latest(new))
        per_doc[base] = {"old": n, "new": new, **{k: r.get(k) for k in
                         ("renumbered", "renumbered_check", "added", "removed", "reworded", "amounts")}}
        for x in r["amounts"]:
            found.setdefault((x["old"], x["new"]), {"docs": set(), "text": x["text"]})["docs"].add(base)
        if base in FORM_KEYS and r.get("renumbered"):
            lines[FORM_KEYS[base]] = r["renumbered"]
        print(f"{base:<14} amounts {len(r['amounts']):>3}  renumbered {len(r.get('renumbered', {})):>3}"
              f"  added {len(r.get('added', [])):>3}  removed {len(r.get('removed', [])):>3}")
    changes = []
    for (o, n), v in found.items():
        changes.append({"old": o, "new": n, "tier": year_diff.tier(o, n, v["docs"]),
                        "docs": sorted(v["docs"]), "example": v["text"]})
    order = {"confirmed": 0, "likely": 1, "review": 2}
    changes.sort(key=lambda c: (order[c["tier"]], -len(c["docs"])))
    # Candidate year map: confirmed and likely amounts only; one new value per old value.
    # When one new amount pairs with different old amounts (e.g. a law changed the old
    # year's figure after its revenue procedure came out), keep the best-supported one
    # and list the rest under "conflicts" for a person to settle.
    amounts, conflicts = {}, {}
    for c in changes:
        if c["tier"] == "review" or float(c["new"]) < 100:
            continue
        k, v = money_str(c["new"]), money_str(c["old"])
        if k not in amounts:
            amounts[k] = v
        elif amounts[k] != v:
            conflicts.setdefault(k, [amounts[k]]).append(v)
    candidate = {"amounts": amounts, "conflicts": conflicts,
                 "years": {new_tag: old_tag} if new_tag.isdigit() else {}, "lines": lines}
    out = ROOT / "build" / f"year_changes_{old_tag}_{new_tag}.json"
    out.write_text(json.dumps({"changes": changes, "candidate_year_map": candidate, "per_doc": per_doc},
                              indent=1, default=list))
    t = {k: sum(c["tier"] == k for c in changes) for k in order}
    print(f"\n{len(changes)} amount changes: {t['confirmed']} confirmed, {t['likely']} likely, {t['review']} to review."
          f"\n{len(conflicts)} new amounts pair with more than one old amount (see candidate_year_map.conflicts)."
          f"\nLine maps for {len(lines)} forms. Written to {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "revisions":
        sys.exit(revisions())
    if len(sys.argv) == 4 and sys.argv[1] == "year":
        sys.exit(year(sys.argv[2], sys.argv[3]))
    print(__doc__)
    sys.exit(2)
