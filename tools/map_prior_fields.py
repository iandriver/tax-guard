#!/usr/bin/env python3
"""
Map the fillable 2025 IRS forms (pinned in irs_sources/, *-2025 entries) to their line numbers, for
mcp/import_prior.mjs. Method: fill every text field with its own token, print the PDF to text, and read
the line number printed just before the token on the same row. Only the lines the importer uses are kept,
and each is checked against the expected label, so a reshuffled form fails here instead of misreading.
Writes mcp/prior2025_fields.json. Needs pdftotext (poppler) and node.
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "irs_sources"
manifest = json.loads((SRC / "manifest.json").read_text())
NEED = {
    "f1040-2025": ["1a", "1z", "2a", "2b", "3a", "3b", "4a", "4b", "5a", "5b", "6a", "6b", "7a", "8", "9", "10", "11a", "12e", "13a", "13b",
                   "14", "15", "16", "23", "24", "25a", "25b", "25d", "26", "34", "36", "37"],
    "f1040s1-2025": ["1", "3", "7", "10", "15", "26"],
    "f1040s2-2025": ["4", "11", "21"],
    "f1040sb-2025": ["2", "4", "6"],
    "f1040sc-2025": ["1", "7", "28", "29", "30", "31"],
    "f1040sd-2025": ["7", "15", "16", "21"],
    "f1040sse-2025": ["3", "4a", "12", "13"],
    "f8606-2025": ["1", "2", "3", "6", "13", "14", "18"],
}
out = {}
for doc, need in NEED.items():
    v = manifest[doc]["versions"][-1]
    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "f"
        subprocess.run(["node", str(ROOT / "tools" / "fill_fields_with_names.mjs"), str(SRC / v["file"]), str(base)], check=True, capture_output=True, cwd=ROOT)
        txt = subprocess.run(["pdftotext", "-layout", str(base) + ".pdf", "-"], check=True, capture_output=True, text=True).stdout
        fields = json.loads(Path(str(base) + ".json").read_text())
    names = {i: n for i, t, n in fields}
    rows, label_of = [], {}
    for line in txt.splitlines():
        toks = [(m.start(), int(m.group(1))) for m in re.finditer(r"Q(\d+)Q", line)]
        if toks: rows.append(toks)
        for pos, i in toks:
            before = re.sub(r"Q\d+Q", " ", line[:pos])
            labs = re.findall(r"(?<![\w$.,])(\d{1,2}[a-z]?)(?![\w,.])", before)
            label_of[i] = labs[-1] if labs else None
    lines = {}
    for i, lab in label_of.items():
        if lab in need: lines[lab] = names[i]          # the last field on a label's row is its amount box
    missing = [n for n in need if n not in lines]
    if missing: sys.exit(f"{doc}: no field found for lines {missing}")
    entry = {"doc": doc, "sha256": v["sha256"], "fields": sorted(n for _, _, n in fields), "lines": {n: lines[n] for n in need}}
    if doc == "f1040sb-2025":   # payer rows have no line numbers: name/amount pairs between the header row and line 2, and between lines 4 and 6
        at = {i: k for k, r in enumerate(rows) for _, i in r}
        row_of = lambda lab: next(at[i] for i, l in label_of.items() if l == lab)
        pairs = [(k, r) for k, r in enumerate(rows) if len(r) == 2 and k > 0]
        entry["interestPayers"] = [[names[r[0][1]], names[r[1][1]]] for k, r in pairs if k < row_of("2")]
        entry["dividendPayers"] = [[names[r[0][1]], names[r[1][1]]] for k, r in pairs if row_of("4") < k < row_of("6")]
    if doc == "f1040sc-2025":
        entry["businessName"], entry["activity"] = names[4], names[2]
    out[doc] = entry
    print(f"{doc}: {len(need)} lines mapped")
(ROOT / "mcp" / "prior2025_fields.json").write_text(json.dumps(out, indent=1))
