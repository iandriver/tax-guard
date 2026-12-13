#!/usr/bin/env python3
"""Print the PDF page numbers (1-based) whose text contains a phrase. Usage: page_of.py file.pdf "phrase" """
import subprocess, sys, re
pdf, phrase = sys.argv[1], sys.argv[2]
txt = subprocess.run(["pdftotext", pdf, "-"], capture_output=True, text=True).stdout
norm = lambda s: re.sub(r"\s+", " ", s.replace("­\n", "").replace("­", ""))
for i, p in enumerate(txt.split("\f"), 1):
    if norm(phrase) in norm(p):
        print(i)
