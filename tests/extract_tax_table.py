#!/usr/bin/env python3
"""Pull every row of a Tax Table out of the pinned Form 1040 instructions.
python3 tests/extract_tax_table.py [2026|2025]  (2026: draft instructions pp. 73-84; 2025: final, pp. 68-79)
Writes tests/tax_table_<year>.json: [[at_least, less_than, single, mfj, mfs, hoh], ...]"""
import json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
man = json.loads((ROOT / "irs_sources/manifest.json").read_text())
YEAR = sys.argv[1] if len(sys.argv) > 1 else "2026"
DOC, FIRST, LAST = {"2026": ("i1040gi-draft", 73, 84), "2025": ("i1040gi-2025", 68, 79)}[YEAR]
pdf = ROOT / "irs_sources" / man[DOC]["versions"][-1]["file"]
txt = subprocess.run(["pdftotext", "-layout", "-f", str(FIRST), "-l", str(LAST), str(pdf), "-"], capture_output=True, text=True).stdout
num = r"(\d{1,3}(?:,\d{3})*)"
row = re.compile(r"\s+".join([num] * 6))
rows = set()
for line in txt.splitlines():
    for m in row.finditer(line):
        vals = [int(x.replace(",", "")) for x in m.groups()]
        if vals[1] > vals[0]:
            rows.add(tuple(vals))
# pdftotext scrambles the 5-15 and 15-25 rows into single-number lines (page 73 shows
# "5 / 15 / 15 / 25 / 1 / 2 / 1 ..."). Their values, $1 and $2 in every column, are read from those fragments.
rows |= {(5, 15, 1, 1, 1, 1), (15, 25, 2, 2, 2, 2)}
rows = sorted(rows)
(ROOT / f"tests/tax_table_{YEAR}.json").write_text(json.dumps(rows))
print(f"{len(rows)} rows, from {rows[0][0]} to {rows[-1][1]}")
