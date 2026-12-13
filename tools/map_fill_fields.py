#!/usr/bin/env python3
"""
Map every numbered amount box on the fillable 2025 IRS forms the filler writes (mcp/fill_forms.mjs).
Same method as tools/map_prior_fields.py: fill each text field with a token, print to text, and take the
line label printed just before the token on its row ("1a Q87Q" -> line 1a). Multi-column rows (Schedule D
lines 1a-3 and 8a-10, Form 8949 rows and totals) are mapped by position and checked against the field's x.
Writes mcp/fill2025_fields.json. Needs pdftotext (poppler) and node.
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "irs_sources"
manifest = json.loads((SRC / "manifest.json").read_text())
FORMS = ["f1040-2025", "f1040s1-2025", "f1040s1a-2025", "f1040s2-2025", "f1040s3-2025", "f1040sa-2025", "f1040sb-2025",
         "f1040sd-2025", "f1040sse-2025", "f8606-2025", "f8959-2025", "f8995-2025", "f8949-2025", "f1040s8812-2025", "f2441-2025", "f8889-2025", "f8960-2025", "f6251-2025", "f8863-2025"]
LABEL = r"(\d{1,2}[a-z]?)"


def tokens(doc):
    v = manifest[doc]["versions"][-1]
    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "f"
        subprocess.run(["node", str(ROOT / "tools" / "fill_fields_with_names.mjs"), str(SRC / v["file"]), str(base)], check=True, capture_output=True, cwd=ROOT)
        txt = subprocess.run(["pdftotext", "-layout", str(base) + ".pdf", "-"], check=True, capture_output=True, text=True).stdout
        fields = json.loads(Path(str(base) + ".json").read_text())
    return v, txt, fields


out = {}
for doc in FORMS:
    v, txt, fields = tokens(doc)
    names = {i: n for i, t, n in fields}
    checks = [n for i, t, n in fields if t == "C"]
    rows = []
    lines = {}
    for line in txt.splitlines():
        toks = [(m.start(), int(m.group(1))) for m in re.finditer(r"Q(\d+)Q", line)]
        if not toks:
            continue
        rows.append((line, [i for _, i in toks]))
        for pos, i in toks:
            before = re.sub(r"Q\d+Q", " ", line[:pos]).rstrip(" (")
            m = re.search(rf"(?:^|(?<=[\s.])){LABEL}$", before)
            if m and m.group(1) not in lines:
                lines[m.group(1)] = names[i]
    if doc == "f1040-2025":     # "20" first matches the "ending ..., 20__" year box in the page 1 header; line 20 is on page 2
        assert "Page1" in lines["20"], lines["20"]
        lines["20"] = next(names[i] for line, ids in rows for i in ids if "Page2" in names[i] and re.search(rf"(?:^|\s)20\s+Q{i}Q", line))
    entry = {"doc": doc, "sha256": v["sha256"], "lines": lines, "checkboxes": checks}
    if doc == "f8606-2025":     # line 10 is printed "x ." with a whole-number box and a decimals box
        pair = [ids for line, ids in rows if len(ids) == 2 and re.search(r"Q\d+Q\s*\.\s*Q\d+Q", line)]
        assert len(pair) == 1, pair
        entry["line10"] = [names[i] for i in pair[0]]
    if doc == "f2441-2025":     # line 8 is printed "X ." with a two-digit decimals box
        dec = [int(m.group(1)) for line, _ in rows for m in [re.search(r"X\s*\.\s*Q(\d+)Q", line)] if m]
        assert len(dec) == 1, dec
        entry["line8"] = names[dec[0]]
    if doc == "f1040s1-2025":   # the 1099-K entry space above Part I has no line number
        ent = [int(m.group(1)) for line, _ in rows for m in [re.search(r"sold at a loss[ .]*Q(\d+)Q", line)] if m]
        assert len(ent) == 1, ent
        entry["form1099KEntry"] = names[ent[0]]
    if doc == "f8889-2025":     # line 1 boxes (self-only, family) and the line 17a box, in page order
        assert len(checks) == 3, checks
        entry["line1"] = {"self-only": checks[0], "family": checks[1]}
        entry["line17a"] = checks[2]
    if doc == "f8863-2025":     # lines 6 and 17 are printed "x . xxx" (a whole-number box and a decimals box); one checkbox on page 1 (line 7)
        pairs = [ids for line, ids in rows if len(ids) == 2 and re.search(r"Q\d+Q\s*\.\s*Q\d+Q", line)]
        assert len(pairs) == 2, pairs
        entry["line6"], entry["line17"] = [[names[i] for i in ids] for ids in pairs]
        page1 = [c for c in checks if "Page1" in c]
        assert len(page1) == 1, page1
        entry["line7box"] = page1[0]
        assert all(k in lines for k in ["1", "2", "3", "4", "5", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16", "18", "19", "27", "28", "29", "30", "31"]), lines
    if doc == "f8995-2025":     # line 1 rows i-v: column (c) is the last box of each row (a: name, b: TIN are never filled)
        entry["rows"] = []
        for r in ("i", "ii", "iii", "iv", "v"):
            cells = sorted((n for n in names.values() if f".Row1{r}[0]." in n), key=lambda n: int(re.search(r"f1_(\d+)", n).group(1)))
            assert len(cells) == 3, (r, cells)
            entry["rows"].append(cells[2])
    if doc == "f1040sd-2025":   # four-column rows (d) proceeds, (e) cost, (g) adjustments, (h) gain or loss
        quad = [ids for _, ids in rows if len(ids) == 4]
        assert len(quad) == 8, quad
        entry["columns"] = {lab: dict(zip("degh", (names[i] for i in ids))) for lab, ids in zip(["1a", "1b", "2", "3", "8a", "8b", "9", "10"], quad)}
    if doc == "f8949-2025":     # two parts: 11 rows of (a)..(h), a totals row (d) (e) (f) (g) (h), six box checkboxes
        parts = []
        for p, pre in ((1, "Page1"), (2, "Page2")):
            rowsP = []
            for r in range(1, 12):
                cells = sorted(n for n in names.values() if f"{pre}[0].Table_Line1_Part{p}[0].Row{r}[0]." in n)
                cells.sort(key=lambda n: int(re.search(r"f\d_(\d+)", n).group(1)))
                assert len(cells) == 8, (p, r, cells)
                rowsP.append(dict(zip("abcdefgh", cells)))
            tot = [ids for line, ids in rows if len(ids) == 5 and "Box" in line]
            assert len(tot) == 2, tot
            parts.append({"rows": rowsP, "totals": dict(zip("defgh", (names[i] for i in tot[p - 1]))),
                          "boxes": dict(zip("ABCGHI" if p == 1 else "DEFJKL", [c for c in checks if f"{pre}[0].c{p}_1[" in c]))})
        entry["parts"] = parts
    out[doc] = entry
    print(f"{doc}: {len(lines)} labeled boxes" + (f", {len(entry.get('columns', {}))} column rows" if "columns" in entry else ""))
(ROOT / "mcp" / "fill2025_fields.json").write_text(json.dumps(out, indent=1))
