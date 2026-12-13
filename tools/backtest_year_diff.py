#!/usr/bin/env python3
"""
Backtest the change finder (tools/year_diff.py) against the 2025 -> 2026 changes
we found and encoded by hand.

Answer key (what a person found by reading the documents):
  graph/ty2025/year_map.json  "lines": form lines that were renumbered (2026 label -> 2025 label)
                              "amounts": dollar amounts that differ (2026 -> 2025)
  params/ty2025.yaml vs params/ty2026.yaml: every dollar parameter that changed

For each answer-key change we ask: did the finder report it from the pinned PDFs alone?
For each finder report not in the key we print it, so a person can sort it into
"noise" or "a change we missed".

  python3 tools/backtest_year_diff.py [--json out.json]
"""
import json, re, sys
from decimal import Decimal
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import year_diff  # noqa: E402

SRC = ROOT / "irs_sources"
FORM_FILES = {"schedule1A": "f1040s1a", "scheduleA": "f1040sa", "form1040": "f1040",
              "form8959": "f8959", "schedule2": "f1040s2", "form8995": "f8995"}


def latest(manifest, name):
    e = manifest.get(name)
    return SRC / e["versions"][-1]["file"] if e else None


def doc_pairs(manifest):
    """(base, old_pdf, new_pdf) for every document pinned in both a 2025 and a 2026 edition."""
    names = set(manifest)
    out = []
    for n in sorted(names):
        if not n.endswith("-2025"):
            continue
        base = n[:-5]
        new = base + "-2026" if base + "-2026" in names else (base + "-draft" if base + "-draft" in names else None)
        if new:
            out.append((base, latest(manifest, n), latest(manifest, new)))
    out.append(("rev-proc", latest(manifest, "rp-24-40"), latest(manifest, "rp-25-32")))
    return out


def dec(s):
    d = Decimal(str(s).replace("$", "").replace(",", ""))
    return d.quantize(Decimal(1)) if d == d.to_integral() else d.quantize(Decimal("0.01"))


def flat(d, p=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from flat(v, f"{p}.{k}" if p else str(k))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            yield from flat(v, f"{p}[{i}]")
    elif isinstance(d, (int, float)) and not isinstance(d, bool):
        yield p, d


def answer_key():
    ym = json.loads((ROOT / "graph/ty2025/year_map.json").read_text())
    amounts = {(dec(old), dec(new)): "year_map" for new, old in ym["amounts"].items()}
    p25 = dict(flat(yaml.safe_load((ROOT / "params/ty2025.yaml").read_text())))
    p26 = dict(flat(yaml.safe_load((ROOT / "params/ty2026.yaml").read_text())))
    for k in p25.keys() & p26.keys():
        a, b = p25[k], p26[k]
        if a != b and (abs(a) >= 100 or abs(b) >= 100) and k != "tax_year":   # dollar amounts, not rates
            amounts.setdefault((dec(a), dec(b)), "params:" + k)
    return ym["lines"], amounts


def main():
    manifest = json.loads((SRC / "manifest.json").read_text())
    key_lines, key_amounts = answer_key()
    found_amounts = {}            # (old, new) -> [doc, ...]
    found_lines = {}
    texts = {}
    per_doc = {}
    for base, old, new in doc_pairs(manifest):
        r = year_diff.diff(old, new)
        per_doc[base] = {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in r.items() if k != "counts"}
        for a in r["amounts"]:
            found_amounts.setdefault((dec(a["old"]), dec(a["new"])), []).append(base)
            texts.setdefault((dec(a["old"]), dec(a["new"])), a["text"][:140])
        if base in FORM_FILES.values():
            found_lines[base] = {**r.get("renumbered_check", {}), **r.get("renumbered", {})}

    # --- amounts ---
    hit = {k: v for k, v in key_amounts.items() if k in found_amounts}
    miss = {k: v for k, v in key_amounts.items() if k not in found_amounts}
    extra = {k: v for k, v in found_amounts.items() if k not in key_amounts}
    # --- line renumbering ---
    line_rows = []
    for form, mp in key_lines.items():
        got = found_lines.get(FORM_FILES[form], {})
        ok = {n: o for n, o in mp.items() if got.get(n) == o}
        wrong = {n: (o, got.get(n)) for n, o in mp.items() if n in got and got[n] != o}
        missed = {n: o for n, o in mp.items() if n not in got}
        extra_l = {n: o for n, o in got.items() if n not in mp}
        line_rows.append((form, len(mp), ok, wrong, missed, extra_l))

    print("AMOUNTS (2025 -> 2026)")
    print(f"  answer key: {len(key_amounts)}   found: {len(hit)}   missed: {len(miss)}"
          f"   recall {len(hit) / len(key_amounts):.0%}")
    for (o, n), src in sorted(miss.items()):
        print(f"  MISSED {o:>10} -> {n:<10} ({src})")
    print(f"  reported but not in the key: {len(extra)}")
    for (o, n), docs in sorted(extra.items(), key=lambda x: -len(x[1]))[:60]:
        print(f"    {o:>10} -> {n:<10} in {', '.join(sorted(set(docs)))[:80]}")

    from collections import Counter
    th = Counter(year_diff.tier(o, n, found_amounts[(o, n)]) for (o, n) in hit)
    tx = Counter(year_diff.tier(o, n, d) for (o, n), d in extra.items())
    print("\n  by trust tier          in key   not in key")
    for t in ("confirmed", "likely", "review"):
        print(f"    {t:<20} {th[t]:>6} {tx[t]:>12}")
    print("\nRENUMBERED LINES (2026 label <- 2025 label)")
    for form, total, ok, wrong, missed, extra_l in line_rows:
        print(f"  {form:<11} key {total:>2}  found {len(ok):>2}  wrong {len(wrong)}  missed {len(missed)}"
              f"  extra {len(extra_l)}")
        for n, (o, g) in wrong.items():
            print(f"      WRONG  {n} <- {o}, finder said {g}")
        for n, o in missed.items():
            print(f"      MISSED {n} <- {o}")
        for n, o in extra_l.items():
            print(f"      EXTRA  {n} <- {o}")

    if "--json" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--json") + 1])
        out.write_text(json.dumps({
            "amounts": {"key": len(key_amounts), "found": len(hit),
                        "tiers_key": dict(th), "tiers_extra": dict(tx),
                        "missed": [[str(o), str(n), s] for (o, n), s in miss.items()],
                        "extra": [[str(o), str(n), sorted(set(d)), year_diff.tier(o, n, d), texts.get((o, n))] for (o, n), d in extra.items()]},
            "lines": [{"form": f, "key": t, "found": len(ok), "wrong": w, "missed": m, "extra": e}
                      for f, t, ok, w, m, e in line_rows],
            "per_doc": per_doc}, indent=1, default=str))


    # Regression floor: fail if the finder gets worse than it was when this test was written
    # (2026-12-12: 113/120 amounts, 38/43 lines, 0 wrong).
    wrong = sum(len(w) for _, _, _, w, _, _ in line_rows)
    found_l = sum(len(ok) for _, _, ok, _, _, _ in line_rows)
    bad = len(hit) < 110 or found_l < 36 or wrong > 0
    print(f"\n{'FAIL' if bad else 'PASS'}: amounts {len(hit)}/{len(key_amounts)} (floor 110), "
          f"lines {found_l}/{sum(t for _, t, *_ in line_rows)} (floor 36), wrong {wrong} (must be 0)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
