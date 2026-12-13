#!/usr/bin/env python3
"""Pull every row of the EIC Table out of the pinned Form 1040 instructions.
python3 tests/extract_eic_table.py [2026|2025]
Writes tests/eic_table_<year>.json: [[at_least, less_than, single0, single1, single2, single3, mfj0, mfj1, mfj2, mfj3], ...]
("single" is the column for single, head of household, qualifying surviving spouse or married filing separately)"""
import json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
man = json.loads((ROOT / "irs_sources/manifest.json").read_text())
YEAR = sys.argv[1] if len(sys.argv) > 1 else "2026"
DOC = {"2026": "i1040gi-draft", "2025": "i1040gi-2025"}[YEAR]
pdf = ROOT / "irs_sources" / man[DOC]["versions"][-1]["file"]
txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
pages = [pg for pg in txt.split("\f") if "(EIC) Table" in pg and "This is not a tax table" in pg]
num = r"(\d{1,3}(?:,\d{3})*)"
cell = r"(\d{1,3}(?:,\d{3})*|\*{1,3})"
row = re.compile(r"(?<![\d,])" + r"\s+".join([num] * 2 + [cell] * 8) + r"(?![\d,])")
# a "*" cell is the row that holds the end of the phase-out; its footnote gives the credit
flat = re.sub(r"\s+", " ", txt)
FOOT = re.findall(
    r"at least \$([\d,]+) but less than \$([\d,]+), and you have (no|one|two|three) qualifying child\w* who ha\w+ (?:a )?valid SSNs?, your credit is \$(\d+)", flat)
foot = {(int(a.replace(",", "")), {"no": 0, "one": 1, "two": 2, "three": 3}[n]): int(c) for a, b, n, c in FOOT}
ends = {(int(a.replace(",", "")), {"no": 0, "one": 1, "two": 2, "three": 3}[n]): int(b.replace(",", "")) for a, b, n, c in FOOT}
stars = {}
rows = set()
for line in "\n".join(pages).splitlines():
    for m in row.finditer(line):
        v = [int(x.replace(",", "")) if not x.startswith("*") else ("*", i) for i, x in enumerate(m.groups())]
        for x in v:
            if isinstance(x, tuple): stars[f"{v[0]},{x[1]}"] = ends[(v[0], (x[1] - 2) % 4)]
        v = [x if not isinstance(x, tuple) else foot[(v[0], (x[1] - 2) % 4)] for x in v]
        if v[1] - v[0] == 50 or (v[0], v[1]) == (1, 50):
            rows.add(tuple(v))
rows = sorted(rows)
gaps = [(a[1], b[0]) for a, b in zip(rows, rows[1:]) if a[1] != b[0]]
(ROOT / f"tests/eic_table_{YEAR}.json").write_text(json.dumps({"rows": rows, "stars": stars}))
print(f"{len(foot)} footnotes; {len(rows)} rows, from {rows[0][0]} to {rows[-1][1]}; gaps: {gaps[:5]}")
