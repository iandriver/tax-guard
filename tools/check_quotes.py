#!/usr/bin/env python3
"""
Check 1 (quote check): every rule's quote must appear word for word in the
pinned source PDF. A made-up or altered citation fails here mechanically.

For each source in rules/*.yaml it:
  1. resolves `doc` to the latest version in irs_sources/manifest.json,
  2. confirms the pinned sha256 (if the rule has one) still matches that version,
  3. extracts the PDF text page by page (pdftotext, reading order),
  4. normalizes whitespace, soft hyphens, curly quotes and dashes,
  5. finds the page where the quote appears ("..." = fragments in order on one page).

  --pin         writes the found page and sha256 back into the rule files
  --year 2025   checks rules/ty2025/*.yaml (last year's rules) and writes build/rules_2025.json
Exit code 1 if any quote is missing or any pinned file changed.
Writes build/rules.json for the MCP server.
"""
import json, re, subprocess, sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "irs_sources"
_page_cache = {}


def norm(s):
    s = re.sub("­\\s*", "", s)                  # soft hyphen at line breaks
    s = s.replace("’", "'").replace("‘", "'")
    s = s.replace("“", '"').replace("”", '"')
    s = re.sub("[‐-―−]", "-", s)      # all dashes -> hyphen
    s = s.replace("ﬁ", "fi").replace("ﬂ", "fl")
    return re.sub(r"\s+", " ", s).strip()


def pages(pdf):
    if pdf not in _page_cache:
        txt = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
        _page_cache[pdf] = [norm(p) for p in txt.split("\f")]
    return _page_cache[pdf]


def find(pdf, quote):
    frags = [norm(f) for f in re.split(r"\s*\.\.\.\s*", quote) if f.strip()]
    for i, p in enumerate(pages(pdf), 1):
        pos = 0
        for f in frags:
            j = p.find(f, pos)
            if j < 0:
                break
            pos = j + len(f)
        else:
            return i
    return None


def main():
    pin = "--pin" in sys.argv
    y25 = "--year" in sys.argv and sys.argv[sys.argv.index("--year") + 1] == "2025"
    rule_dir = ROOT / "rules" / ("ty2025" if y25 else "")
    manifest = json.loads((SRC / "manifest.json").read_text())
    failures, out = 0, []
    for rf in sorted(rule_dir.glob("*.yaml")):
        rules = yaml.safe_load(rf.read_text())
        changed_file = False
        for r in rules:
            if r.get("port") == "needs_review":
                print(f"FAIL  {r['id']}: 2025 port needs review (a quote wasn't found in the 2025 document)"); failures += 1
            for s in r["sources"]:
                entry = manifest.get(s["doc"])
                if not entry:
                    print(f"FAIL  {r['id']}: unknown doc {s['doc']}"); failures += 1; continue
                v = entry["versions"][-1]
                if s.get("sha256") and s["sha256"] != v["sha256"]:
                    print(f"STALE {r['id']}: {s['doc']} changed since this rule was checked "
                          f"({s['sha256'][:10]} -> {v['sha256'][:10]}). Re-verify the rule.")
                    failures += 1; continue
                page = find(SRC / v["file"], s["quote"])
                if page is None:
                    print(f"FAIL  {r['id']}: quote not found in {v['file']}\n      \"{s['quote'][:90]}...\"")
                    failures += 1; continue
                if s.get("page") and s["page"] != page:
                    print(f"MOVED {r['id']}: {s['doc']} quote now on page {page} (was {s['page']})")
                if pin and (s.get("page") != page or s.get("sha256") != v["sha256"]):
                    s["page"], s["sha256"] = page, v["sha256"]; changed_file = True
                s["_file"], s["_page"], s["_url"] = v["file"], page, entry["url"]
                print(f"ok    {r['id']:<32} {s['doc']} p{page}")
            out.append({**r, "_rulefile": rf.name})
        if pin and changed_file:
            clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rules]
            for r in clean:
                r["sources"] = [{k: v for k, v in s.items() if not k.startswith("_")} for s in r["sources"]]
            header = "".join(l + "\n" for l in rf.read_text().splitlines() if l.startswith("#"))
            rf.write_text(header + "\n" + yaml.safe_dump(clean, sort_keys=False, allow_unicode=True, width=100))
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / ("rules_2025.json" if y25 else "rules.json")).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    n = sum(len(r["sources"]) for r in out)
    print(f"\n{n - failures} of {n} quotes verified across {len(out)} rules.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
