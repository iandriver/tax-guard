#!/usr/bin/env python3
"""Search extracted IRS text by regex and show page number + context.
Usage: grep_src.py <txtfile> <regex> [context_lines]"""
import re, sys
path, pat = sys.argv[1], sys.argv[2]
ctx = int(sys.argv[3]) if len(sys.argv) > 3 else 6
pages = open(path, encoding="utf-8").read().split("\f")
for pno, page in enumerate(pages, 1):
    lines = page.split("\n")
    for i, l in enumerate(lines):
        if re.search(pat, l):
            print(f"--- p{pno} L{i}")
            print("\n".join(lines[max(0, i-2):i+ctx]))
